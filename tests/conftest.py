import pytest

from api import access


class NoLimits(access.Limiter):
    def take(self, bucket, rules):
        return None


@pytest.fixture(autouse=True)
def plain_reader(monkeypatch):
    # POST /runs reads every request with one Qwen call (agents/spec_agent.plan_request). A test that doesn't script
    # that call gets a plain reading in its place: a stand for the picked device, or a part that fits no device.
    # Tests that script it (a "reader" fixture) set their own after this one
    from agents import spec_agent

    real = spec_agent.plan_request

    async def plan_request(request, selected=None, **kw):
        if "chat" in kw:
            # the test scripts the Qwen call itself
            return await real(request, selected, **kw)
        spec = spec_agent.GeneralSpec.model_validate({
            "part": "part", "purpose": "what the request asks for", "clear": True,
            "device_kind": "library" if selected is not None else "none",
            "device_id": selected.id if selected is not None else None, "device_name": None, "device_width": None,
            "device_height": None, "device_thickness": None, "sizes": [], "missing_info": [],
            "part_type": "stand" if selected is not None else "object", "tilt_deg": None,
            "face_up": "-Y" if selected is not None else "+Z", "open_ports": [], "must_be_stable": True,
            "objective": "min_material", "bed": None, "notes": "",
        })
        return spec_agent.resolve(spec, request, selected, [selected] if selected is not None else [])

    monkeypatch.setattr(spec_agent, "plan_request", plan_request)


@pytest.fixture(autouse=True)
def open_api(monkeypatch):
    # the GX10's .env may set allowed origins; tests start without them.
    # Set to empty rather than deleted: a module that calls load_dotenv() mid-test (llm/client.py) only fills unset names.
    monkeypatch.setenv("CORS_ORIGINS", "")
    # tests start runs back to back, so nothing is counted here; tests/test_access.py puts the real limits back
    monkeypatch.setattr(access, "limiter", NoLimits())
