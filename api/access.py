"""Who may use the GX10 from a public page: allowed origins, rate limits for visitors, phone calls only from the venue."""

import ipaddress
import math
from functools import lru_cache
import os
import re
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

CALL_REFUSED = "Phone calls are only available at the venue."

# (most hits, window in seconds) per bucket
RUN_RULES = [(1, 30.0), (20, 3600.0)]
VOICE_RULES = [(30, 3600.0)]
VOICE_CALL_RULES = [(3, 3600.0)]
# a 200 answer carrying this header started nothing (POST /runs asked a question instead), so it isn't counted
NOTHING_STARTED = "x-caliper-nothing-started"

# the GX10 itself, private networks and the venue's subnet: the kiosk and the laptops next to it
LOCAL_NETS = [
    ipaddress.ip_network(net)
    for net in ("127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "169.233.0.0/16")
]
# what a tunnel or proxy adds on the way in (cloudflared, ngrok): a request with one of these isn't local
FORWARDING = (
    b"x-forwarded-for", b"x-forwarded-host", b"x-forwarded-proto", b"forwarded", b"x-real-ip", b"cf-connecting-ip", b"cf-ray",
)


def _wildcard(entry: str) -> str:
    # a * stands for one or more letters, digits or dashes inside a host name, never a dot
    return re.escape(entry).replace(r"\*", "[a-z0-9-]+")


class OriginPolicy:
    """CORS_ORIGINS from .env: exact origins and *-patterns (e.g. Vercel previews); empty allows every origin."""

    def __init__(self, raw: str):
        entries = [e.strip().rstrip("/") for e in re.split(r"[,\s]+", raw) if e.strip()]
        self.open = not entries
        self.exact = [e for e in entries if "*" not in e]
        patterns = [_wildcard(e) for e in entries if "*" in e]
        self.regex = "|".join(f"(?:{p})" for p in patterns) or None
        self._compiled = re.compile(self.regex) if self.regex else None

    def allows(self, origin: str) -> bool:
        if self.open:
            return True
        return origin in self.exact or bool(self._compiled and self._compiled.fullmatch(origin))


@lru_cache(maxsize=8)
def origin_policy(raw: str) -> OriginPolicy:
    # parsed once per CORS_ORIGINS value, not on every request
    return OriginPolicy(raw)


def _header(scope, name: bytes) -> str:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode("latin-1")
    return ""


def same_origin(scope) -> bool:
    # the UI the API serves itself (the kiosk) opens its socket on its own host
    origin, host = _header(scope, b"origin"), _header(scope, b"host")
    return bool(origin and host) and urlsplit(origin).netloc.lower() == host.lower()


def client_ip(scope) -> str:
    peer = (scope.get("client") or ("", 0))[0]
    # the tunnel runs on this machine, so only a loopback peer's forwarded address is believed
    if peer in ("127.0.0.1", "::1"):
        # the last address is the one the tunnel added; anything before it is whatever the visitor sent
        forwarded = _header(scope, b"x-forwarded-for").split(",")[-1].strip() or _header(scope, b"cf-connecting-ip").strip()
        if forwarded:
            return forwarded
    return peer or "unknown"


def is_local(scope) -> bool:
    """True for a request straight from the GX10 or its local network: the real peer address, with nothing forwarded."""
    if any(name in FORWARDING for name, _ in scope.get("headers", [])):
        return False
    try:
        peer = ipaddress.ip_address((scope.get("client") or ("", 0))[0])
    except ValueError:
        return False
    # ::ffff:10.0.0.9 is 10.0.0.9 on a socket that takes both kinds of address
    peer = getattr(peer, "ipv4_mapped", None) or peer
    return any(peer in net for net in LOCAL_NETS)


class Limiter:
    """Sliding-window counters kept in memory; they start over when the API restarts."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def take(self, bucket: str, rules: list[tuple[int, float]]) -> float | None:
        """Records a hit and returns None, or returns the seconds to wait when a rule is already full."""
        now = self.clock()
        with self._lock:
            hits = self._hits.setdefault(bucket, deque())
            longest = max(window for _, window in rules)
            while hits and now - hits[0] >= longest:
                hits.popleft()
            wait = 0.0
            for most, window in rules:
                recent = [t for t in hits if now - t < window]
                if len(recent) >= most:
                    # the oldest hit that still counts has to leave the window first
                    wait = max(wait, recent[-most] + window - now)
            if wait > 0:
                return wait
            hits.append(now)
            return None

    def give_back(self, bucket: str) -> None:
        # a start that failed (busy, bad request) shouldn't use up the visitor's allowance
        with self._lock:
            hits = self._hits.get(bucket)
            if hits:
                hits.pop()

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = Limiter()


def _wait_text(seconds: float) -> str:
    seconds = math.ceil(seconds)
    return f"{seconds} s" if seconds < 120 else f"{math.ceil(seconds / 60)} min"


def _bucket(path: str, ip: str, local: bool) -> tuple[str, list[tuple[int, float]], str] | None:
    if path == "/voice/call":
        # only local requests get this far, and the phone still rings 3 times an hour at most
        return "voice_call", VOICE_CALL_RULES, "Voice calls are limited to 3 an hour"
    if local:
        # the kiosk and the laptops next to it aren't counted
        return None
    if path == "/runs":
        return f"run:{ip}", RUN_RULES, "Runs are limited to one every 30 s and 20 an hour per visitor"
    if path in ("/voice/transcribe", "/voice/speak"):
        # each of the two has its own count
        return f"{path[1:]}:{ip}", VOICE_RULES, "Voice is limited to 30 requests an hour per visitor"
    return None


class Access:
    """CORS (with the socket's origin check) around the visitors' rate limits and the phone-call rule."""

    def __init__(self, app):
        self.app = app
        self._cors: tuple[str, CORSMiddleware] | None = None

    def _cors_app(self, raw: str, policy: OriginPolicy) -> CORSMiddleware:
        # rebuilt only when CORS_ORIGINS changes (tests change it; the API reads .env once at start)
        if self._cors is None or self._cors[0] != raw:
            allow = ["*"] if policy.open else policy.exact
            cors = CORSMiddleware(
                self._guard, allow_origins=allow, allow_origin_regex=policy.regex, allow_methods=["*"],
                allow_headers=["*"], expose_headers=["Retry-After"], max_age=600,
            )
            self._cors = (raw, cors)
        return self._cors[1]

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        raw = os.getenv("CORS_ORIGINS", "").strip()
        policy = origin_policy(raw)
        if scope["type"] == "websocket":
            origin = _header(scope, b"origin")
            # browsers always send Origin on a socket; scripts and tests may not
            if origin and not policy.allows(origin) and not same_origin(scope):
                return await send({"type": "websocket.close", "code": 4403, "reason": "origin not allowed"})
            return await self.app(scope, receive, send)
        await self._cors_app(raw, policy)(scope, receive, send)

    async def _guard(self, scope, receive, send):
        # anyone may use every route. Visitors from outside the GX10's own network are counted on the POSTs below,
        # and only a request from that network makes the phone ring
        if scope["method"] != "POST":
            return await self.app(scope, receive, send)
        local = is_local(scope)
        if scope["path"] == "/voice/call" and not local:
            return await JSONResponse({"detail": CALL_REFUSED}, status_code=403)(scope, receive, send)
        bucket = _bucket(scope["path"], client_ip(scope), local)
        if bucket is None:
            return await self.app(scope, receive, send)
        name, rules, what = bucket
        wait = limiter.take(name, rules)
        if wait is not None:
            return await _refuse(429, f"{what}: try again in {_wait_text(wait)}.", wait)(scope, receive, send)
        status, started = 500, True

        async def watch(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                status = message["status"]
                started = all(k.lower() != NOTHING_STARTED.encode() for k, _ in message.get("headers", []))
            await send(message)

        try:
            await self.app(scope, receive, watch)
        finally:
            # a start that failed, or a question instead of a run, doesn't use up the visitor's allowance
            if status >= 400 or not started:
                limiter.give_back(name)


def _refuse(code: int, detail: str, wait: float) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=code, headers={"Retry-After": str(math.ceil(wait))})
