import json
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.websockets import WebSocketDisconnect

from api import access, replay, store
from api import warmup as warmup_api
from api.main import app

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "sample_events.jsonl"
EXAMPLE = ROOT / "grammar" / "examples" / "zenscreen_wedge_slot.json"
RUN = {"request": "a stand for my ZenScreen", "device_id": "zenscreen", "n_designers": 2, "mode": "grammar"}
ORIGINS = "https://caliper.vercel.app, https://caliper-*-team.vercel.app,http://localhost:5173"
VERCEL = "https://caliper.vercel.app"
PREVIEW = "https://caliper-git-vercel-live-team.vercel.app"
EVIL = "https://caliper.vercel.app.evil.example"

# a request as the API sees it: (peer address, the headers a tunnel on the GX10 adds)
LOCAL = ("127.0.0.1", {})
VENUE = ("169.233.80.14", {})
TUNNEL = ("127.0.0.1", {"X-Forwarded-For": "203.0.113.7", "Cf-Connecting-Ip": "203.0.113.7"})
# someone who reached port 8080 from outside without the tunnel
OUTSIDE = ("203.0.113.7", {})
WHERE = pytest.mark.parametrize("where", [LOCAL, VENUE, TUNNEL], ids=["gx10", "venue", "tunnel"])
VISITORS = pytest.mark.parametrize("where", [TUNNEL, OUTSIDE], ids=["tunnel", "outside"])
NEARBY = pytest.mark.parametrize("where", [LOCAL, VENUE], ids=["gx10", "venue"])
REFUSED = "Phone calls are only available at the venue."


@pytest.fixture(autouse=True)
def limits(monkeypatch):
    # the real limits, fresh for every test (tests/conftest.py turns them off everywhere else)
    monkeypatch.setattr(access, "limiter", access.Limiter())


@pytest.fixture
def visit(tmp_path, monkeypatch):
    # the real API as one visitor sees it: visit(peer, headers) is a client from that address
    monkeypatch.setenv("DB_PATH", str(tmp_path / "caliper.db"))
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setattr(store, "DEMO_ASSETS", tmp_path / "demo_assets")
    monkeypatch.setenv("REPLAY", "true")
    monkeypatch.setattr(replay, "fixture_path", lambda: SAMPLE)
    monkeypatch.setenv("REPLAY_SPEED", "40")

    @contextmanager
    def visitor(peer: str = "testclient", headers: dict | None = None):
        with TestClient(app, client=(peer, 50000), headers=headers) as c:
            yield c

    return visitor


@pytest.fixture
def client(visit):
    with visit() as c:
        yield c


@pytest.fixture
def public(monkeypatch):
    # the API as the tunnel exposes it: only the Vercel origins
    monkeypatch.setenv("CORS_ORIGINS", ORIGINS)


async def _ok(request):
    return JSONResponse({"ok": True})


def stub(peer: str = "127.0.0.1", headers: dict | None = None) -> TestClient:
    # Access around an app where every POST route exists, so the voice rules can be read without ElevenLabs or the GX10
    paths = ["/runs", "/runs/{run_id}/cancel", "/review", "/warmup", "/voice/transcribe", "/voice/speak", "/voice/call"]
    inner = Starlette(routes=[Route(p, _ok, methods=["POST", "GET"]) for p in paths])
    return TestClient(access.Access(inner), client=(peer, 50000), headers=headers)


def test_cors_allows_the_listed_origins_and_previews(client, public):
    for origin in (VERCEL, PREVIEW, "http://localhost:5173"):
        r = client.options("/runs", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type",
        })
        assert r.status_code == 200, origin
        assert r.headers["access-control-allow-origin"] == origin
        assert client.get("/status", headers={"Origin": origin}).headers["access-control-allow-origin"] == origin


def test_cors_refuses_other_origins(client, public):
    for origin in (EVIL, "https://caliper-x.evil.vercel.app", "https://other-git-main-team.vercel.app"):
        r = client.options("/runs", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        assert r.status_code == 400, origin
        assert "access-control-allow-origin" not in client.get("/status", headers={"Origin": origin}).headers


def test_cors_stays_open_without_cors_origins(client):
    assert client.get("/status", headers={"Origin": EVIL}).headers["access-control-allow-origin"] == "*"


def test_socket_origin_check(client, public):
    run_id = client.post("/runs", json=RUN).json()["run_id"]
    for headers in ({"Origin": VERCEL}, {"Origin": PREVIEW}, {"Origin": "http://testserver"}, {}):
        with client.websocket_connect(f"/ws/runs/{run_id}", headers=headers) as sock:
            assert sock.receive_json()["run_id"] == run_id
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect(f"/ws/runs/{run_id}", headers={"Origin": EVIL}):
            pass
    assert refused.value.code == 4403


@WHERE
def test_anyone_can_run_stop_review_and_warm_up(visit, public, monkeypatch, where):
    async def warm():
        return {"seconds": 0.1, "prompt_tokens": 4321}

    monkeypatch.setattr(warmup_api, "warm", warm)
    with visit(*where) as c:
        # no key anywhere, and the page on Vercel can read every answer
        page = {"Origin": VERCEL}
        r = c.post("/runs", json=RUN, headers=page)
        assert r.status_code == 200 and r.json()["run_id"].startswith("run_")
        assert r.headers["access-control-allow-origin"] == VERCEL
        # the routes' own answers, not a refusal: no such run to stop, no such device to review against
        r = c.post("/runs/run_00000000/cancel", headers=page)
        assert r.status_code == 409 and "nothing to stop" in r.json()["detail"]
        review = {"template": json.loads(EXAMPLE.read_text(encoding="utf-8")), "twin_id": "toaster", "task": "01_zenscreen_stand"}
        r = c.post("/review", json=review, headers=page)
        assert r.status_code == 404 and r.json()["detail"] == "unknown twin_id 'toaster'"
        assert c.post("/warmup", headers=page).json() == {"seconds": 0.1, "prompt_tokens": 4321}
        # a page loaded before the passcode went away still sends its key: it is simply ignored
        assert c.post("/warmup", headers={**page, "X-Caliper-Key": "an old passcode"}).status_code == 200
        assert "passcode" not in c.get("/status").json()
        # nothing left to unlock
        assert c.post("/unlock").status_code in (404, 405)


@WHERE
def test_voice_needs_no_key(where):
    c = stub(*where)
    assert c.post("/voice/transcribe").status_code == 200
    assert c.post("/voice/speak").status_code == 200


@VISITORS
def test_run_starts_are_rate_limited_per_visitor(visit, public, where):
    with visit(*where) as c:
        assert c.post("/runs", json=RUN).status_code == 200
        r = c.post("/runs", json=RUN, headers={"Origin": VERCEL})
        assert r.status_code == 429
        assert r.json()["detail"].startswith("Runs are limited to one every 30 s and 20 an hour per visitor")
        assert 0 < int(r.headers["retry-after"]) <= 30
        assert r.headers["access-control-allow-origin"] == VERCEL


@NEARBY
def test_the_kiosk_and_its_network_are_not_held_back(visit, where):
    # Stop & run on the kiosk works at any time: a request straight from the GX10's own network isn't counted
    with visit(*where) as c:
        for _ in range(3):
            assert c.post("/runs", json=RUN).status_code == 200


def test_a_visitor_cant_pass_for_the_kiosk(visit):
    # whatever the page says about itself, a forwarded request is a visitor's
    claims = {"X-Forwarded-For": "127.0.0.1", "X-Caliper-Local": "1", "Origin": "http://127.0.0.1:8080"}
    with visit("127.0.0.1", claims) as c:
        assert c.post("/runs", json=RUN).status_code == 200
        assert c.post("/runs", json=RUN).status_code == 429


def test_each_visitor_through_the_tunnel_has_their_own_run_allowance(visit):
    with visit("127.0.0.1", {"X-Forwarded-For": "203.0.113.7"}) as first:
        assert first.post("/runs", json=RUN).status_code == 200
        assert first.post("/runs", json=RUN).status_code == 429
        # an address made up in front of the tunnel's own doesn't get a fresh allowance
        assert first.post("/runs", json=RUN, headers={"X-Forwarded-For": "198.51.100.9, 203.0.113.7"}).status_code == 429
    with visit("127.0.0.1", {"X-Forwarded-For": "203.0.113.8"}) as second:
        assert second.post("/runs", json=RUN).status_code == 200


def test_failed_starts_dont_use_the_allowance(client):
    bad = {**RUN, "device_id": "no_such_twin"}
    assert client.post("/runs", json=bad).status_code == 404
    assert client.post("/runs", json=RUN).status_code == 200


def test_rate_limit_windows():
    now = [0.0]
    lim = access.Limiter(clock=lambda: now[0])
    # one every 30 s
    assert lim.take("run:a", access.RUN_RULES) is None
    now[0] = 10
    assert lim.take("run:a", access.RUN_RULES) == pytest.approx(20)
    assert lim.take("run:b", access.RUN_RULES) is None
    # 20 an hour: 19 more, 30 s apart, then the 21st waits for the first to leave the hour
    for i in range(1, 20):
        now[0] = 30 * i
        assert lim.take("run:a", access.RUN_RULES) is None
    now[0] = 30 * 20
    assert lim.take("run:a", access.RUN_RULES) == pytest.approx(3600 - 600)
    now[0] = 3600
    assert lim.take("run:a", access.RUN_RULES) is None


@pytest.mark.parametrize("path", ["/voice/transcribe", "/voice/speak"])
def test_voice_is_limited_to_30_an_hour_per_client(path):
    other = "/voice/speak" if path == "/voice/transcribe" else "/voice/transcribe"
    visitor = stub("127.0.0.1", {"X-Forwarded-For": "203.0.113.7"})
    for _ in range(30):
        assert visitor.post(path).status_code == 200
    r = visitor.post(path)
    assert r.status_code == 429 and r.json()["detail"].startswith("Voice is limited to 30 requests an hour per visitor")
    assert 0 < int(r.headers["retry-after"]) <= 3600
    # the other voice route has its own count, and so does every other visitor
    assert visitor.post(other).status_code == 200
    assert stub("127.0.0.1", {"X-Forwarded-For": "203.0.113.8"}).post(path).status_code == 200
    # the kiosk and its network aren't counted
    for peer in ("127.0.0.1", "169.233.80.14"):
        nearby = stub(peer)
        assert [nearby.post(path).status_code for _ in range(35)] == [200] * 35
    # reading is never counted
    assert visitor.get(path).status_code == 200


def test_voice_calls_are_capped_for_everyone():
    for peer in ("127.0.0.1", "169.233.80.14", "10.0.0.9"):
        assert stub(peer).post("/voice/call").status_code == 200
    r = stub("192.168.1.20").post("/voice/call")
    assert r.status_code == 429 and r.json()["detail"].startswith("Voice calls are limited to 3 an hour")
    assert stub("127.0.0.1").get("/voice/call").status_code == 200


@pytest.mark.parametrize("peer", ["127.0.0.1", "::1", "10.0.0.9", "172.16.0.1", "172.31.255.254", "192.168.1.20", "169.254.3.4", "169.233.80.14"])
def test_voice_call_is_allowed_from_the_gx10_and_the_local_network(peer):
    assert stub(peer).post("/voice/call").json() == {"ok": True}


@pytest.mark.parametrize("peer, headers", [
    # through the tunnel: its own loopback connection, with the visitor's address forwarded
    TUNNEL,
    ("127.0.0.1", {"X-Forwarded-For": "203.0.113.7"}),
    ("127.0.0.1", {"Cf-Connecting-Ip": "203.0.113.7"}),
    ("127.0.0.1", {"Forwarded": "for=203.0.113.7"}),
    ("127.0.0.1", {"X-Real-Ip": "203.0.113.7"}),
    ("127.0.0.1", {"X-Forwarded-Proto": "https"}),
    ("127.0.0.1", {"X-Forwarded-Host": "caliper.example"}),
    ("127.0.0.1", {"Cf-Ray": "8f1c2d3e4f5a6b7c-SJC"}),
    # a forwarded address that claims to be local is still forwarded
    ("127.0.0.1", {"X-Forwarded-For": "127.0.0.1"}),
    ("127.0.0.1", {"X-Forwarded-For": "169.233.80.14, 203.0.113.7"}),
    ("169.233.80.14", {"X-Forwarded-For": "10.0.0.9"}),
    # straight from somewhere else
    OUTSIDE,
    ("172.32.0.1", {}),
    ("169.232.80.14", {}),
    ("::ffff:203.0.113.7", {}),
    ("2001:db8::7", {}),
    ("testclient", {}),
    ("", {}),
])
def test_voice_call_is_refused_from_anywhere_else(peer, headers):
    c = stub(peer, headers)
    # nothing the client says about itself changes the answer
    for claim in ({}, {"X-Caliper-Local": "1", "X-Caliper-Key": "anything", "Origin": "http://127.0.0.1:8080", "Host": "127.0.0.1:8080"}):
        r = c.post("/voice/call?local=1", headers=claim, json={"local": True, "call_allowed": True})
        assert r.status_code == 403, (peer, headers, claim)
        assert r.json() == {"detail": REFUSED}
    # the rest of voice still answers them
    assert c.post("/voice/speak").status_code == 200


def test_refused_calls_dont_use_the_call_cap(public):
    outside = stub(*TUNNEL)
    for _ in range(5):
        r = outside.post("/voice/call", headers={"Origin": VERCEL})
        assert r.status_code == 403
        # the page can read the refusal, not just see a network error
        assert r.headers["access-control-allow-origin"] == VERCEL
    assert stub("127.0.0.1").post("/voice/call").status_code == 200


def test_mapped_ipv4_peers_count_as_their_ipv4_address():
    assert stub("::ffff:192.168.1.20").post("/voice/call").status_code == 200


def test_status_says_whether_this_client_may_ask_for_a_call(visit):
    for where, allowed in ((LOCAL, True), (VENUE, True), (TUNNEL, False), (OUTSIDE, False), (("testclient", {}), False)):
        with visit(*where) as c:
            assert c.get("/status").json()["call_allowed"] is allowed, where
            # asking for a different answer doesn't give one
            assert c.get("/status?call_allowed=true", headers={"X-Call-Allowed": "true"}).json()["call_allowed"] is allowed


def test_client_ip_trusts_forwarding_only_from_the_local_tunnel():
    def scope(peer, **headers):
        return {"client": (peer, 1234), "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]}

    assert access.client_ip(scope("127.0.0.1", cf_connecting_ip="203.0.113.7")) == "203.0.113.7"
    # the tunnel adds the visitor's address last; what comes before it is the visitor's own claim
    assert access.client_ip(scope("::1", x_forwarded_for="10.0.0.1, 198.51.100.2")) == "198.51.100.2"
    assert access.client_ip(scope("127.0.0.1", x_forwarded_for="198.51.100.2", cf_connecting_ip="1.2.3.4")) == "198.51.100.2"
    # someone on the LAN can't pick their own address
    assert access.client_ip(scope("10.0.0.9", x_forwarded_for="1.2.3.4")) == "10.0.0.9"
    assert access.client_ip(scope("127.0.0.1")) == "127.0.0.1"
