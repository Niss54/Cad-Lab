"""Sets up Caliper Voice's cloud side from the GX10: checks balances, picks the voice, creates the "Caliper" phone agent."""
# usage (on the GX10, in ~/caliper-api, venv on):
#   python scripts/voice_agent.py balance          ElevenLabs plan and credits left, and whether it could bill past them
#   python scripts/voice_agent.py twilio           the Twilio account type (must be Trial), its numbers, masked
#   python scripts/voice_agent.py verify           Twilio calls CALIPER_NOTIFY_PHONE; type the printed code on its keypad
#   python scripts/voice_agent.py voices           premade English voices to pick from
#   python scripts/voice_agent.py token            make CALIPER_LLM_TOKEN (once), then restart the API so /llm/ opens
#   python scripts/voice_agent.py llm              ask Qwen "how many grams?" through the tunnel, the way the agent will
#   python scripts/voice_agent.py setup [VOICE_ID] save the voice, create or update the agent, import the Twilio number
#   python scripts/voice_agent.py agent            what the agent on ElevenLabs uses as its LLM right now
# the agent's answers come from Qwen on this GX10 (ElevenLabs "Custom LLM"), so setup needs the tunnel up; run it
# again after the tunnel's URL changes
# ids go into the API's .env (ENV_FILE, default ~/caliper-api/.env); keys are never printed, only their last 4 characters

import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = Path(os.getenv("ENV_FILE", ROOT / ".env"))
load_dotenv(ENV_FILE)

AGENT_NAME = "Caliper"
# English agents use the English Flash model (elevenlabs.io/docs/overview/models)
AGENT_TTS_MODEL = "eleven_flash_v2"
SYSTEM_PROMPT = (
    "You are Caliper, a CAD assistant running on an ASUS GX10. Answer ONLY from this run summary: {{details}}. "
    "If asked something not in it, say you don't have that number. Keep answers under 2 sentences. "
    "Never invent measurements."
)
# what the agent knows before a call fills these in (they're always sent with a call)
PLACEHOLDERS = {"summary": "Caliper finished a run.", "details": "No run summary was sent."}
# a short call: the summary, a question or two, goodbye
MAX_CALL_S = 180
# no end_call tool (our /llm/ door passes no tools), so a quiet line hangs up by itself
SILENCE_HANGUP_S = 20
API = "https://api.elevenlabs.io"


def env(name: str) -> str:
    return os.getenv(name, "").strip()


def masked(value: str) -> str:
    return f"...{value[-4:]}" if value else "(not set)"


def save(name: str, value: str) -> None:
    """Rewrites ENV_FILE with name=value (the old line dropped), readable only by this user."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.is_file() else []
    lines = [line for line in lines if not line.startswith(f"{name}=")] + [f"{name}={value}"]
    fd, tmp = tempfile.mkstemp(dir=ENV_FILE.parent, prefix=".env.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, ENV_FILE)
    os.environ[name] = value
    print(f"saved {name} {'(hidden)' if name == 'CALIPER_LLM_TOKEN' else masked(value)}")


def client():
    from elevenlabs.client import ElevenLabs

    if not env("ELEVENLABS_API_KEY"):
        sys.exit(f"ELEVENLABS_API_KEY isn't set in {ENV_FILE}: run bash scripts/voice_env.sh first")
    return ElevenLabs(api_key=env("ELEVENLABS_API_KEY"), timeout=20)


def balance() -> None:
    sub = client().user.subscription.get()
    used, limit = sub.character_count, sub.character_limit
    print(f"plan: {sub.tier}, status: {sub.status}")
    print(f"credits: {used:,} used of {limit:,}, {limit - used:,} left")
    if sub.next_character_count_reset_unix:
        from datetime import UTC, datetime

        print(f"resets: {datetime.fromtimestamp(sub.next_character_count_reset_unix, UTC):%Y-%m-%d %H:%M} UTC")
    # usage-based billing lets a paid plan run past its credits and bill the card for the rest
    extend = getattr(sub, "allowed_to_extend_character_limit", None)
    print(f"can bill past the credits (usage-based billing): {'YES - turn it off before live tests' if extend else 'no'}")


def _twilio_get(path: str) -> dict:
    sid, token = env("TWILIO_ACCOUNT_SID"), env("TWILIO_AUTH_TOKEN")
    if not sid or not token:
        sys.exit(f"TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN aren't both set in {ENV_FILE}")
    res = httpx.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}{path}", auth=(sid, token), timeout=15)
    if res.status_code == 401:
        sys.exit("Twilio refused the SID/token (401): check TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN")
    res.raise_for_status()
    return res.json()


def twilio_check() -> bool:
    """Prints the account's type and numbers; True only for a Trial account (it has no card to charge)."""
    account = _twilio_get(".json")
    kind = account.get("type")
    print(f"Twilio account {masked(env('TWILIO_ACCOUNT_SID'))}: type {kind}, status {account.get('status')}")
    try:
        bal = _twilio_get("/Balance.json")
        print(f"trial credit left: {bal.get('balance')} {bal.get('currency')}")
    except httpx.HTTPError:
        pass
    own = [n["phone_number"] for n in _twilio_get("/IncomingPhoneNumbers.json")["incoming_phone_numbers"]]
    print(f"numbers: {[masked(n) for n in own]}; TWILIO_FROM_NUMBER {masked(env('TWILIO_FROM_NUMBER'))} "
          f"{'is' if env('TWILIO_FROM_NUMBER') in own else 'is NOT'} one of them")
    verified = [c["phone_number"] for c in _twilio_get("/OutgoingCallerIds.json")["outgoing_caller_ids"]]
    print(f"verified caller ids: {[masked(n) for n in verified]}; CALIPER_NOTIFY_PHONE "
          f"{'is' if env('CALIPER_NOTIFY_PHONE') in verified else 'is NOT'} verified")
    return kind == "Trial" and env("TWILIO_FROM_NUMBER") in own


def verify() -> None:
    """Starts Twilio's caller-id check: it calls the number, and whoever answers types the code printed here."""
    sid, token, number = env("TWILIO_ACCOUNT_SID"), env("TWILIO_AUTH_TOKEN"), env("CALIPER_NOTIFY_PHONE")
    if not (sid and token and number):
        sys.exit(f"TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and CALIPER_NOTIFY_PHONE aren't all set in {ENV_FILE}")
    verified = [c["phone_number"] for c in _twilio_get("/OutgoingCallerIds.json")["outgoing_caller_ids"]]
    if number in verified:
        print(f"{masked(number)} is already a verified caller id")
        return
    res = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/OutgoingCallerIds.json", auth=(sid, token),
                     data={"PhoneNumber": number, "FriendlyName": "Caliper notify"}, timeout=20)
    if res.status_code >= 400:
        sys.exit(f"Twilio didn't start the check ({res.status_code}): {res.json().get('message', '')}")
    print(f"Twilio is calling {masked(number)} now. Type this code on the phone's keypad: {res.json()['validation_code']}")
    print("then run: python scripts/voice_agent.py twilio")


def voices() -> None:
    res = client().voices.search(category="premade", page_size=100)
    for v in res.voices:
        labels = v.labels or {}
        if labels.get("language", "en") not in ("en", "english") and "english" not in str(labels).lower():
            continue
        print(f"{v.voice_id}  {v.name:<12} {labels.get('gender', ''):<7} {labels.get('accent', ''):<12} "
              f"{labels.get('use_case') or labels.get('use case') or ''}  {(v.description or '')[:60]}")


def public_url() -> str:
    """The tunnel's https address: CALIPER_PUBLIC_URL in .env, else what scripts/tunnel.sh wrote down."""
    url = env("CALIPER_PUBLIC_URL")
    noted = ROOT / "artifacts" / "tunnel_url.txt"
    if not url and noted.is_file():
        url = noted.read_text(encoding="utf-8").strip()
    return url.rstrip("/")


def served_model() -> str:
    """The model name llama-server itself reports."""
    base = (env("LLM_URL") or "http://127.0.0.1:8001").rstrip("/")
    try:
        return httpx.get(f"{base}/v1/models", timeout=5).json()["data"][0]["id"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return env("MODEL_NAME") or "qwen3.6"


def make_token() -> None:
    if env("CALIPER_LLM_TOKEN"):
        print("CALIPER_LLM_TOKEN is already set")
        return
    save("CALIPER_LLM_TOKEN", secrets.token_urlsafe(32))
    print("restart the API (only when /status shows no live_run and no review) so /llm/ opens")


def store_secret() -> str:
    """Puts the token into the ElevenLabs workspace as a secret; the agent sends it as its bearer token."""
    headers = {"xi-api-key": env("ELEVENLABS_API_KEY")}
    token, known = env("CALIPER_LLM_TOKEN"), env("ELEVENLABS_LLM_SECRET_ID")
    if known:
        res = httpx.patch(f"{API}/v1/convai/secrets/{known}", headers=headers, timeout=20,
                          json={"type": "update", "name": f"caliper_qwen_{known[-4:]}", "value": token})
        if res.status_code == 200:
            return known
    res = httpx.post(f"{API}/v1/convai/secrets", headers=headers, timeout=20,
                     json={"type": "new", "name": f"caliper_qwen_{secrets.token_hex(3)}", "value": token})
    if res.status_code != 200:
        sys.exit(f"ElevenLabs didn't store the token as a secret ({res.status_code}): {res.text[:200]}")
    save("ELEVENLABS_LLM_SECRET_ID", res.json()["secret_id"])
    return env("ELEVENLABS_LLM_SECRET_ID")


def custom_llm(url: str, model: str, secret_id: str) -> dict:
    """ElevenLabs "Custom LLM": the agent posts the conversation to {url}/chat/completions with the secret as its key."""
    return {"url": f"{url}/llm/v1", "model_id": model, "api_key": {"secret_id": secret_id},
            "api_type": "chat_completions"}


def conversation_config(voice_id: str, llm: dict) -> dict:
    return {
        "agent": {
            # the call opens with our own deterministic run sentence
            "first_message": "{{summary}}",
            "language": "en",
            "dynamic_variables": {"dynamic_variable_placeholders": PLACEHOLDERS},
            # answers come from Qwen on the GX10, never from a cloud model
            "prompt": {"prompt": SYSTEM_PROMPT, "temperature": 0, "llm": "custom-llm", "custom_llm": llm},
        },
        "tts": {"voice_id": voice_id, "model_id": AGENT_TTS_MODEL},
        "turn": {"silence_end_call_timeout": SILENCE_HANGUP_S},
        "conversation": {"max_duration_seconds": MAX_CALL_S},
    }


def ask_qwen(url: str, token: str | None) -> httpx.Response:
    details = "Lightest passing stand: 90 grams. Designers: 8, passed: 3."
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.post(f"{url}/llm/v1/chat/completions", headers=headers, timeout=40, json={
        "model": "caliper", "stream": False,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT.replace("{{details}}", details)},
                     {"role": "user", "content": "How many grams?"}],
    })


def check_llm() -> bool:
    """Asks Qwen through the tunnel the way the agent will, and checks the door is shut without the token."""
    url, token = public_url(), env("CALIPER_LLM_TOKEN")
    if not url or not token:
        print("needs the tunnel up (bash scripts/tunnel.sh start) and CALIPER_LLM_TOKEN (python scripts/voice_agent.py token)")
        return False
    res = ask_qwen(url, token)
    answer = res.json()["choices"][0]["message"]["content"] if res.status_code == 200 else res.text[:200]
    print(f"with the token, through {url}: {res.status_code} {answer!r}")
    shut = ask_qwen(url, None).status_code
    other = httpx.get(f"{url}/llm/v1/models", headers={"Authorization": f"Bearer {token}"}, timeout=20).status_code
    print(f"without the token: {shut} (should be 401); any other /llm/ path: {other} (should be 404)")
    return res.status_code == 200 and shut == 401 and other == 404


def show_agent() -> None:
    agent = client().conversational_ai.agents.get(env("ELEVENLABS_AGENT_ID"))
    prompt = agent.conversation_config.agent.prompt
    llm = prompt.custom_llm
    print(f"agent {agent.name} ({agent.agent_id}): llm {prompt.llm}")
    print(f"custom llm: {llm.url if llm else None}, model {llm.model_id if llm else None}")


def setup(voice_id: str | None) -> None:
    c = client()
    if voice_id:
        save("ELEVENLABS_VOICE_ID", voice_id)
    voice_id = env("ELEVENLABS_VOICE_ID")
    if not voice_id:
        sys.exit("pick a voice first: python scripts/voice_agent.py voices, then setup VOICE_ID")

    if not check_llm():
        sys.exit("not setting up the agent: its answers must come from Qwen on the GX10, and that door isn't working")
    config = conversation_config(voice_id, custom_llm(public_url(), served_model(), store_secret()))
    if env("ELEVENLABS_AGENT_ID"):
        c.conversational_ai.agents.update(env("ELEVENLABS_AGENT_ID"), name=AGENT_NAME, conversation_config=config)
        print(f"updated agent {AGENT_NAME} ({env('ELEVENLABS_AGENT_ID')})")
    else:
        agent = c.conversational_ai.agents.create(name=AGENT_NAME, conversation_config=config, tags=["caliper"])
        save("ELEVENLABS_AGENT_ID", agent.agent_id)

    if env("ELEVENLABS_PHONE_NUMBER_ID"):
        print(f"phone number already imported ({env('ELEVENLABS_PHONE_NUMBER_ID')})")
        return
    # only a Trial Twilio account: it has no card behind it to charge
    if not twilio_check():
        sys.exit("not importing the number: the Twilio account must be a Trial account that owns TWILIO_FROM_NUMBER")
    number = env("TWILIO_FROM_NUMBER")
    for existing in c.conversational_ai.phone_numbers.list():
        if getattr(existing, "phone_number", None) == number:
            save("ELEVENLABS_PHONE_NUMBER_ID", existing.phone_number_id)
            return
    from elevenlabs.conversational_ai.phone_numbers.types.phone_numbers_create_request_body import (
        PhoneNumbersCreateRequestBody_Twilio,
    )

    # outbound only: Caliper calls out and never needs to answer
    made = c.conversational_ai.phone_numbers.create(request=PhoneNumbersCreateRequestBody_Twilio(
        phone_number=number, label=AGENT_NAME, sid=env("TWILIO_ACCOUNT_SID"), token=env("TWILIO_AUTH_TOKEN"),
        supports_inbound=False, supports_outbound=True,
    ))
    save("ELEVENLABS_PHONE_NUMBER_ID", made.phone_number_id)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "balance":
        balance()
    elif cmd == "twilio":
        print("OK: Trial account, number owned" if twilio_check() else "NOT READY (see above)")
    elif cmd == "verify":
        verify()
    elif cmd == "voices":
        voices()
    elif cmd == "token":
        make_token()
    elif cmd == "llm":
        print("OK: Qwen answers through the tunnel" if check_llm() else "NOT READY (see above)")
    elif cmd == "agent":
        show_agent()
    elif cmd == "setup":
        setup(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        print(json.dumps({"usage": "python scripts/voice_agent.py balance|twilio|verify|voices|token|llm|setup [VOICE_ID]|agent"}))
        sys.exit(2)


if __name__ == "__main__":
    main()
