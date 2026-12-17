"""Talk to Caliper: makes or updates the ElevenLabs agent that designs live with a caller (phone and browser).

ElevenLabs is the voice only. The agent's words come from Qwen on this GX10 (the /llm/ door, api/agent_llm.py), and
every fact it says comes from Caliper's own tools (api/voice_tools.py), which it reaches through the tunnel with a
token. The "Call me" agent (scripts/voice_agent.py) stays as it is.
usage (on the GX10, in ~/caliper-api, venv on, tunnel up):
  python scripts/talk_agent.py setup      token, secret, the three tools and the agent; run again after a tunnel restart
  python scripts/talk_agent.py show       what the agent and its tools point at
  python scripts/talk_agent.py tools      call the three tools through the tunnel, the way the agent will
"""

import importlib.util
import json
import secrets
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("voice_agent", ROOT / "scripts" / "voice_agent.py")
va = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(va)

AGENT_NAME = "Caliper Talk"
FIRST_MESSAGE = "Hi, this is Caliper on the GX10. What would you like me to design?"
SYSTEM_PROMPT = (
    "You are Caliper, a CAD assistant running on an ASUS GX10. Ask what part they need and for which device. "
    "Call start_design with their request in their own words and the device they named. "
    "While it runs, call run_status every ~15 s and tell the caller the latest sentence briefly. "
    "When it finishes, give: how many designs passed, time to the first pass, the lightest design's grams and "
    "whether it's print-ready. Only say numbers that come from the tools; if you don't have one, say so. "
    "If start_design returns a question, ask it. If it returns an error, say it. "
    "Speak in short plain sentences; this is a phone call."
)
TOOL_HEADER = "x-caliper-tool-token"
# a live run with 4 designers takes about a minute or two; the call can wait for it
MAX_CALL_S = 600
# after this long without the caller speaking, the agent speaks (and checks the run) on its own
TURN_TIMEOUT_S = 12
SILENCE_HANGUP_S = 120
# the pages allowed to show the agent's widget
WIDGET_HOSTS = ["caliper-olive.vercel.app", "localhost", "169.233.72.176"]


def _headers() -> dict:
    return {"xi-api-key": va.env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"}


def _ok(res: httpx.Response, what: str) -> dict:
    if res.status_code >= 300:
        sys.exit(f"ElevenLabs refused to {what} ({res.status_code}): {res.text[:300]}")
    return res.json()


def tool_token() -> str:
    if not va.env("VOICE_TOOL_TOKEN"):
        va.save("VOICE_TOOL_TOKEN", secrets.token_urlsafe(32))
        print("restart the API (only when /status shows no live_run and no review) so /voice/tools opens")
    return va.env("VOICE_TOOL_TOKEN")


def tool_secret() -> str:
    """VOICE_TOOL_TOKEN as an ElevenLabs workspace secret; the tools send it as their header."""
    value, known = tool_token(), va.env("ELEVENLABS_TOOL_SECRET_ID")
    if known:
        res = httpx.patch(f"{va.API}/v1/convai/secrets/{known}", headers=_headers(), timeout=20,
                          json={"type": "update", "name": f"caliper_tools_{known[-4:]}", "value": value})
        if res.status_code == 200:
            return known
    made = _ok(httpx.post(f"{va.API}/v1/convai/secrets", headers=_headers(), timeout=20,
                          json={"type": "new", "name": f"caliper_tools_{secrets.token_hex(3)}", "value": value}),
               "store the tool token")
    va.save("ELEVENLABS_TOOL_SECRET_ID", made["secret_id"])
    return made["secret_id"]


def tool_configs(url: str, secret_id: str) -> list[dict]:
    auth = {TOOL_HEADER: {"secret_id": secret_id}}
    return [
        {"type": "webhook", "name": "devices", "response_timeout_secs": 10,
         "description": "The devices Caliper already knows, by name and size in millimeters. Call it when the caller "
                        "asks what devices work or names a device you are unsure of.",
         "api_schema": {"url": f"{url}/voice/tools/devices", "method": "GET", "request_headers": auth}},
        {"type": "webhook", "name": "start_design", "response_timeout_secs": 30,
         "description": "Starts a real design run on the GX10. Returns run_id when it started, or a question to ask "
                        "the caller when a number is missing (then call it again with the answer added), or an error.",
         "api_schema": {"url": f"{url}/voice/tools/start_design", "method": "POST", "request_headers": auth,
                        "request_body_schema": {"type": "object", "required": ["request"], "properties": {
                            "request": {"type": "string", "description": "What the caller wants made, in their own "
                                                                         "words, with every size and angle they said."},
                            "device": {"type": "string", "description": "The device it is for, as the caller named it. "
                                                                        "Leave it out if they named none."}}}}},
        {"type": "webhook", "name": "run_status", "response_timeout_secs": 15,
         "description": "How the run is going: state, designers, passed, first_pass_s, best grams and print-ready, "
                        "and last_event_sentence to read to the caller.",
         "api_schema": {"url": f"{url}/voice/tools/run_status", "method": "GET", "request_headers": auth,
                        "query_params_schema": {"required": ["run_id"], "properties": {
                            "run_id": {"type": "string", "description": "The run_id start_design returned."}}}}},
    ]


def upsert_tools(url: str, secret_id: str) -> list[str]:
    known = [i for i in va.env("ELEVENLABS_TALK_TOOL_IDS").split(",") if i]
    ids = []
    for i, config in enumerate(tool_configs(url, secret_id)):
        if i < len(known):
            res = httpx.patch(f"{va.API}/v1/convai/tools/{known[i]}", headers=_headers(), timeout=20,
                              json={"tool_config": config})
            if res.status_code == 200:
                ids.append(known[i])
                continue
        ids.append(_ok(httpx.post(f"{va.API}/v1/convai/tools", headers=_headers(), timeout=20,
                                  json={"tool_config": config}), f"make the {config['name']} tool")["id"])
    va.save("ELEVENLABS_TALK_TOOL_IDS", ",".join(ids))
    return ids


def agent_body(voice_id: str, llm: dict, tool_ids: list[str]) -> dict:
    return {
        "name": AGENT_NAME,
        "tags": ["caliper"],
        "conversation_config": {
            "agent": {
                "first_message": FIRST_MESSAGE,
                "language": "en",
                # Qwen on the GX10 writes every answer and decides when to call the tools
                "prompt": {"prompt": SYSTEM_PROMPT, "temperature": 0, "llm": "custom-llm", "custom_llm": llm,
                           "tool_ids": tool_ids},
            },
            "tts": {"voice_id": voice_id, "model_id": va.AGENT_TTS_MODEL},
            "turn": {"turn_timeout": TURN_TIMEOUT_S, "silence_end_call_timeout": SILENCE_HANGUP_S},
            "conversation": {"max_duration_seconds": MAX_CALL_S},
        },
        "platform_settings": {
            # anyone may talk to it, but only from our own pages
            "auth": {"enable_auth": False, "allowlist": [{"hostname": h} for h in WIDGET_HOSTS]},
            "widget": {"variant": "compact", "text_input_enabled": True, "transcript_enabled": True,
                       "action_text": "Talk to Caliper", "start_call_text": "Start talking", "end_call_text": "End"},
        },
    }


def setup() -> None:
    url = va.public_url()
    if not url:
        sys.exit("the tunnel isn't up: bash scripts/tunnel.sh start (the agent reaches Qwen and the tools through it)")
    if not va.check_llm():
        sys.exit("not setting up: the /llm/ door isn't answering through the tunnel")
    voice_id = va.env("ELEVENLABS_VOICE_ID")
    if not voice_id:
        sys.exit("ELEVENLABS_VOICE_ID isn't set: python scripts/voice_agent.py voices, then setup VOICE_ID")
    tool_ids = upsert_tools(url, tool_secret())
    llm = va.custom_llm(url, va.served_model(), va.store_secret())
    body = agent_body(voice_id, llm, tool_ids)
    agent_id = va.env("ELEVENLABS_TALK_AGENT_ID")
    if agent_id:
        _ok(httpx.patch(f"{va.API}/v1/convai/agents/{agent_id}", headers=_headers(), timeout=30, json=body),
            "update the agent")
        print(f"updated agent {AGENT_NAME} ({agent_id}) at {url}")
    else:
        made = _ok(httpx.post(f"{va.API}/v1/convai/agents/create", headers=_headers(), timeout=30, json=body),
                   "make the agent")
        va.save("ELEVENLABS_TALK_AGENT_ID", made["agent_id"])
        print(f"made agent {AGENT_NAME} ({made['agent_id']}) at {url}")


def show() -> None:
    agent = _ok(httpx.get(f"{va.API}/v1/convai/agents/{va.env('ELEVENLABS_TALK_AGENT_ID')}", headers=_headers(),
                          timeout=20), "read the agent")
    prompt = agent["conversation_config"]["agent"]["prompt"]
    print(f"agent {agent['name']} ({agent['agent_id']}): llm {prompt['llm']} at {(prompt.get('custom_llm') or {}).get('url')}")
    for tool_id in prompt.get("tool_ids") or []:
        tool = _ok(httpx.get(f"{va.API}/v1/convai/tools/{tool_id}", headers=_headers(), timeout=20), "read a tool")
        cfg = tool["tool_config"]
        print(f"  tool {cfg['name']}: {cfg['api_schema']['method']} {cfg['api_schema']['url']}")


def try_tools() -> None:
    url, h = va.public_url(), {TOOL_HEADER: tool_token()}
    print("devices without the token:", httpx.get(f"{url}/voice/tools/devices", timeout=20).status_code, "(should be 401)")
    res = httpx.get(f"{url}/voice/tools/devices", headers=h, timeout=20)
    print("devices:", res.status_code, [d["name"] for d in res.json().get("devices", [])] if res.status_code == 200 else res.text[:200])
    res = httpx.get(f"{url}/voice/tools/run_status", params={"run_id": "run_00000000"}, headers=h, timeout=20)
    print("run_status of an unknown run:", res.status_code, json.dumps(res.json())[:120])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"setup": setup, "show": show, "tools": try_tools}.get(cmd, lambda: sys.exit(__doc__))()
