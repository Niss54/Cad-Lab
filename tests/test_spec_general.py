import asyncio

import pytest

from agents import load_prompt, spec_agent
from agents.spec_agent import GeneralSpec, numbers_in, plan_request, question_for, resolve
from llm.client import LLMError, schema_for
from twins.accuracy import twin_accuracy
from twins.models import NO_DEVICE, DeviceTwin, load_twin
from twins.tmp import FROM_NUMBERS, find_twin, library_twins, save_temp_twin

LIBRARY = [load_twin("zenscreen"), load_twin("gx10")]


def spec(**over) -> GeneralSpec:
    base = {
        "part": "desk stand for a phone", "purpose": "Holds a phone upright on a desk", "clear": True,
        "device_kind": "new", "device_id": None, "device_name": "phone", "device_width": {"value": 71, "unit": "mm"},
        "device_height": {"value": 147, "unit": "mm"}, "device_thickness": {"value": 8, "unit": "mm"}, "sizes": [],
        "missing_info": [], "part_type": "stand", "tilt_deg": None, "face_up": "-Y", "open_ports": [],
        "must_be_stable": True, "objective": "min_material", "bed": None, "notes": "",
    }
    return GeneralSpec.model_validate({**base, **over})


def size(what: str, value: float, kind: str, unit: str = "mm") -> dict:
    return {"what": what, "value": value, "unit": unit, "kind": kind}


def free(**over) -> GeneralSpec:
    none = {"device_kind": "none", "device_name": None, "device_width": None, "device_height": None,
            "device_thickness": None, "part_type": "object", "face_up": "+Z"}
    return spec(**{**none, **over})


def test_numbers_are_read_as_written():
    assert numbers_in("phone 71x147x8 mm, 7,5 cm tall, MB169CK") == [71, 147, 8, 7.5, 169]
    assert numbers_in("a cup") == []


def test_schema_is_flat_and_small_enough_for_the_decoder():
    text = str(schema_for(GeneralSpec))
    assert "$ref" not in text and "$defs" not in text


def test_new_device_with_all_three_sizes_becomes_a_temporary_twin():
    plan = resolve(spec(), "a stand for my phone, 71 x 147 x 8 mm", None, LIBRARY)
    assert plan.question is None and plan.new_twin and not plan.library
    assert plan.twin.id.startswith("tmp_") and plan.twin.name == f"phone {FROM_NUMBERS}"
    # X width, Y thickness, Z height, standing on z = 0
    assert plan.twin.bbox_mm() == (71, 8, 147)
    assert plan.twin.ports == [] and plan.twin.mass_g is None
    assert twin_accuracy(plan.twin) == "estimated"
    assert plan.sheet.device_id == plan.twin.id and plan.sheet.part_type == "stand"
    assert plan.sheet.part == "desk stand for a phone" and plan.sheet.notes.startswith("Holds a phone upright")
    assert plan.run_args() == {"sheet": plan.sheet, "tell_request": True}
    # the device's three sizes ride in the sheet too, checked against the twin
    assert [(s.what, s.mm, s.kind) for s in plan.sheet.sizes] == [
        ("phone width", 71, "device"), ("phone height", 147, "device"), ("phone thickness", 8, "device")]


def test_units_are_converted_in_code():
    cm = spec(device_width={"value": 7.1, "unit": "cm"}, device_height={"value": 14.7, "unit": "cm"},
              device_thickness={"value": 0.8, "unit": "cm"})
    plan = resolve(cm, "stand for a phone 7.1 x 14.7 x 0.8 cm", None, LIBRARY)
    assert plan.twin.bbox_mm() == pytest.approx((71, 8, 147))
    inch = spec(device_width={"value": 3, "unit": "in"}, device_height={"value": 6, "unit": "in"},
                device_thickness={"value": 0.5, "unit": "in"})
    assert resolve(inch, "phone is 3 by 6 by 0.5 inches", None, LIBRARY).twin.bbox_mm() == pytest.approx((76.2, 12.7, 152.4))


def test_a_size_the_person_never_wrote_is_asked_for_not_used():
    # the model filled in a thickness of 8 that isn't in the text
    plan = resolve(spec(), "a stand for my phone, it is 71 wide and 147 tall", None, LIBRARY)
    assert plan.sheet is None and plan.twin is None
    assert plan.missing_info == ["the phone's thickness in mm"]
    assert plan.question == "What is the phone's thickness in mm?"


def test_no_sizes_at_all_asks_for_all_three_in_one_question():
    blank = spec(device_width=None, device_height=None, device_thickness=None, missing_info=["the phone's size"])
    plan = resolve(blank, "a stand for my phone", None, LIBRARY)
    # the model's own vague question about the device is replaced by the exact sizes
    assert plan.missing_info == ["the phone's width, height and thickness in mm"]
    assert plan.question == "What are the phone's width, height and thickness in mm?"


def test_a_name_ending_in_s_gets_a_plain_apostrophe():
    s = spec(device_name="headphones", device_width=None, device_height=None, device_thickness=None)
    plan = resolve(s, "a holder for my headphones", None, LIBRARY)
    assert plan.question == "What are the headphones' width, height and thickness in mm?"


def test_zero_or_negative_sizes_are_asked_again():
    bad = spec(device_thickness={"value": 0, "unit": "mm"})
    plan = resolve(bad, "phone 71 x 147 x 0 mm", None, LIBRARY)
    assert plan.missing_info == ["the phone's thickness in mm"]


def test_other_missing_things_are_asked_in_the_same_question():
    s = spec(missing_info=["the cable's diameter"])
    plan = resolve(s, "a stand for my phone 71 x 147 x 8 mm with a clip for its cable", None, LIBRARY)
    assert plan.question == "What is the cable's diameter?"
    both = spec(device_thickness=None, missing_info=["the cable's diameter"])
    plan = resolve(both, "a stand for my phone 71 x 147 mm with a clip for its cable", None, LIBRARY)
    assert plan.question == "What are the phone's thickness in mm and the cable's diameter?"


def test_no_device_gives_a_sheet_with_no_twin_and_no_device_fields():
    cup = free(part="drinking cup", purpose="A drinking cup with a flat bottom", tilt_deg=70, open_ports=["usb_c"], face_up="-Y",
               part_type="stand")
    plan = resolve(cup, "a cup", None, LIBRARY)
    assert plan.twin is None and plan.question is None and not plan.new_twin
    assert plan.sheet.device_id == NO_DEVICE and plan.sheet.part_type == "object"
    assert plan.sheet.orientation.tilt_deg is None and plan.sheet.orientation.face_up == "+Z"
    assert plan.sheet.open_ports == []
    assert plan.sheet.notes.startswith("A drinking cup with a flat bottom") and plan.sheet.sizes is None


def test_library_device_named_in_the_request_uses_the_library_twin_and_a_sheet_read_from_the_request():
    s = spec(device_kind="library", device_id="zenscreen", device_name=None, device_width=None, device_height=None,
             device_thickness=None, tilt_deg=70, open_ports=["usb_c", "hdmi"])
    plan = resolve(s, "a stand for my ASUS ZenScreen at 70 degrees with the USB-C port open", None, LIBRARY)
    assert plan.twin.id == "zenscreen" and plan.library and not plan.new_twin
    # the run gets the sheet read from the request and the request's own words, like any other run
    assert plan.run_args() == {"sheet": plan.sheet, "tell_request": True}
    assert plan.sheet.device_id == "zenscreen" and plan.sheet.orientation.tilt_deg == 70
    # only ports the twin really has, and the angle is no size
    assert plan.sheet.open_ports == ["usb_c"] and plan.sheet.sizes is None


def test_a_library_id_that_does_not_exist_is_treated_as_the_persons_own_device():
    s = spec(device_kind="library", device_id="iphone", device_width=None, device_height=None, device_thickness=None)
    plan = resolve(s, "a stand for my phone", None, LIBRARY)
    assert plan.twin is None and plan.question == "What are the phone's width, height and thickness in mm?"


def test_picked_device_wins_and_nothing_is_missing():
    s = spec(missing_info=["the screen's size"], device_width=None)
    plan = resolve(s, "a stand for this screen", LIBRARY[0], LIBRARY)
    assert plan.twin is LIBRARY[0] and plan.question is None and plan.library and plan.ignored_device is None
    assert plan.run_args() == {"sheet": plan.sheet, "tell_request": True} and plan.sheet.device_id == "zenscreen"


def test_a_picked_device_is_left_out_when_the_request_is_for_a_part_that_fits_none():
    cup = free(part="drinking cup", purpose="A cup to drink from")
    plan = resolve(cup, "a cup", LIBRARY[0], LIBRARY)
    assert plan.twin is None and plan.ignored_device == "zenscreen" and plan.question is None
    assert plan.sheet.device_id == NO_DEVICE and plan.sheet.part_type == "object" and plan.sheet.part == "drinking cup"


def test_tilt_and_bed_count_only_when_the_person_wrote_them():
    words = "a stand for my phone 71 x 147 x 8 mm"
    made_up = spec(tilt_deg=65, bed=[{"value": 180, "unit": "mm"}] * 3)
    plan = resolve(made_up, words, None, LIBRARY)
    assert plan.sheet.orientation.tilt_deg is None and plan.sheet.bed_mm == [220, 220, 250]
    asked = spec(tilt_deg=65, bed=[{"value": 18, "unit": "cm"}] * 3)
    plan = resolve(asked, words + " at 65 degrees, my printer is 18 x 18 x 18 cm", None, LIBRARY)
    assert plan.sheet.orientation.tilt_deg == 65 and plan.sheet.bed_mm == [180, 180, 180]
    # "leaning back 20 degrees" is 70 from the desk
    lean = resolve(spec(tilt_deg=70), words + " leaning back 20 degrees", None, LIBRARY)
    assert lean.sheet.orientation.tilt_deg == 70


def test_a_description_with_an_invented_number_is_replaced_by_the_persons_own_words():
    made_up = free(part="cup", purpose="A cup 90 mm tall with a 3 mm wall")
    plan = resolve(made_up, "a cup for my desk", None, LIBRARY)
    assert plan.sheet.notes == "a cup for my desk" and plan.sheet.part == "cup"
    named = free(part="cup 90 mm tall", purpose="A cup")
    assert resolve(named, "a cup for my desk", None, LIBRARY).sheet.part == "a cup for my desk"
    kept = free(part="cup", purpose="A cup 90 mm tall")
    assert resolve(kept, "a cup, 90 mm tall", None, LIBRARY).sheet.notes.startswith("A cup 90 mm tall")


def test_unclear_request_gets_one_plain_question():
    plan = resolve(free(clear=False), "asdf qwer zxcv", None, LIBRARY)
    assert plan.sheet is None and plan.question == spec_agent.NOT_CLEAR


def test_question_wording():
    assert question_for(["the phone's width, height and thickness in mm"]).startswith("What are ")
    assert question_for(["the cable's diameter"]) == "What is the cable's diameter?"


def test_plan_request_makes_one_call_with_the_library_and_the_request():
    seen = {}

    async def chat(messages, model_cls, temperature=0.7, max_tokens=2048, **kw):
        seen["messages"], seen["model"] = messages, model_cls
        return free(part="A wall hook"), {"tokens_in": 10, "tokens_out": 5, "seconds": 0.1}

    calls = []
    plan = asyncio.run(plan_request("a wall hook", chat=chat, on_call=lambda who, info: calls.append(who), library=LIBRARY))
    assert seen["model"] is GeneralSpec and len(calls) == 1 and calls[0] == "spec"
    assert seen["messages"][0]["content"] == load_prompt("spec_general")
    user = seen["messages"][1]["content"]
    assert "zenscreen" in user and "gx10" in user and "The person picked no device." in user
    assert user.endswith("Request: a wall hook")
    assert plan.sheet.device_id == NO_DEVICE


def test_plan_request_reports_a_failed_call_and_raises():
    async def chat(*a, **kw):
        raise LLMError("no answer", {"seconds": 1.0})

    calls = []
    with pytest.raises(LLMError):
        asyncio.run(plan_request("a hook", chat=chat, on_call=lambda who, info: calls.append(info), library=LIBRARY))
    assert calls and calls[0]["ok"] is False


def test_temporary_twins_are_saved_and_found_for_their_run_only(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTIFACT_DIR", str(tmp_path))
    plan = resolve(spec(), "a stand for my phone, 71 x 147 x 8 mm", None, LIBRARY)
    assert find_twin(plan.twin.id) is None
    path = save_temp_twin(plan.twin)
    assert path.parent == tmp_path / "twins_tmp"
    assert find_twin(plan.twin.id) == plan.twin
    assert isinstance(find_twin("gx10"), DeviceTwin)
    assert find_twin(NO_DEVICE) is None and find_twin(None) is None and find_twin("../etc/passwd") is None
    # a typed-in twin never joins the library
    assert all(not t.id.startswith("tmp_") for t in library_twins())


def test_every_size_the_person_wrote_goes_on_the_sheet_in_mm_with_its_kind():
    box = free(part="box with a lid", sizes=[size("length", 80, "overall"), size("width", 60, "overall"),
                                            size("height", 4, "overall", "cm"), size("screw hole", 4, "hole")])
    plan = resolve(box, "a small box with a lid, 80 x 60 mm and 4 cm tall, with an M4 screw hole", None, LIBRARY)
    assert [(s.what, s.mm, s.kind, s.said) for s in plan.sheet.sizes] == [
        ("length", 80, "overall", "80 mm"), ("width", 60, "overall", "60 mm"), ("height", 40, "overall", "4 cm"),
        ("screw hole", 4, "hole", "4 mm")]
    # the older outer-size field is no longer written: the sizes check covers it
    assert plan.sheet.part_size_mm is None


def test_a_size_the_person_never_wrote_or_wrote_as_an_angle_is_left_out():
    made_up = free(sizes=[size("height", 90, "overall")])
    assert resolve(made_up, "a cup", None, LIBRARY).sheet.sizes is None
    angle = free(sizes=[size("tilt", 70, "overall")])
    assert resolve(angle, "a stand at 70 degrees", None, LIBRARY).sheet.sizes is None
    both = free(sizes=[size("width", 70, "overall")])
    assert [s.mm for s in resolve(both, "70 mm wide, tilted 70 degrees", None, LIBRARY).sheet.sizes] == [70]
    assert resolve(free(), "a cup", None, LIBRARY).sheet.sizes is None


def test_a_part_that_fits_a_device_keeps_its_own_sizes_and_the_devices():
    s = spec(sizes=[size("slot depth", 15, "depth")])
    plan = resolve(s, "a stand for my phone, 71 x 147 x 8 mm, with a slot 15 mm deep", None, LIBRARY)
    assert [(x.mm, x.kind) for x in plan.sheet.sizes] == [(15, "depth"), (71, "device"), (147, "device"), (8, "device")]


def test_a_sheet_without_the_new_fields_is_written_as_before():
    from twins.models import ConstraintSheet, constraint_sheet_json_schema

    plain = ConstraintSheet(part_type="object", device_id=NO_DEVICE, orientation={"tilt_deg": None, "face_up": "+Z"},
                            open_ports=[], must_be_stable=False, objective="min_material", notes="a cup")
    schema = constraint_sheet_json_schema()["properties"]
    for key in ("part_size_mm", "part", "sizes"):
        assert key not in plain.model_dump() and f'"{key}":' not in plain.model_dump_json()
        # Qwen never fills these in: they are not in the schema the legacy sheet call is held to
        assert key not in schema
    sized = resolve(free(sizes=[size("height", 80, "overall")]), "a cup 80 mm tall", None, LIBRARY).sheet
    again = ConstraintSheet.model_validate_json(sized.model_dump_json())
    assert again == sized and again.sizes[0].mm == 80 and again.part == "desk stand for a phone"


def test_a_question_about_the_parts_own_size_is_never_asked():
    # a live run asked "What are the tray's width and the tray's depth?": the designers choose those
    tray = free(part="rectangular pencil tray", missing_info=["the tray's width", "the tray's depth"])
    plan = resolve(tray, "a rectangular pencil tray 180 mm long with 3 mm walls and two dividers inside", None, LIBRARY)
    assert plan.question is None and plan.sheet is not None
    # a size of something else the part fits is still asked for
    clip = free(part="cable clip", missing_info=["the cable's diameter"])
    assert resolve(clip, "a clip for my cable", None, LIBRARY).question == "What is the cable's diameter?"
    assert spec_agent.head_noun("door hook for a backpack") == "hook" and spec_agent.head_noun("box with a lid") == "box"
