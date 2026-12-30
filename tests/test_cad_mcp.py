"""Regression tests for the local MCP server's preview and error contracts."""

from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from typing import Any

import pytest

from cad_mcp import server
from cad_studio import CadDocument


@pytest.fixture(autouse=True)
def isolated_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = CadDocument(title="Original drawing")
    doc.add_line(0, 0, 100, 0)
    monkeypatch.setattr(server, "_STATE", {"doc": doc, "history": []})


def call(name: str, **arguments: Any) -> dict[str, Any]:
    response = server.handle_message({
        "jsonrpc": "2.0",
        "id": "tool-request",
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    assert response is not None
    assert response["jsonrpc"] == "2.0"
    assert response["id"] == "tool-request"
    assert "error" not in response
    return response["result"]


def payload(result: dict[str, Any]) -> dict[str, Any]:
    assert result["isError"] is False, result["content"]
    return json.loads(result["content"][0]["text"])


@pytest.mark.parametrize("existing_file", [False, True], ids=["new-dxf", "existing-dxf"])
def test_preview_preserves_drawing_history_and_file(tmp_path: Path, existing_file: bool) -> None:
    original = deepcopy(server._STATE["doc"])
    payload(call("cad_create_2bhk_floorplan", title="Active plan"))
    before = deepcopy(server._STATE)
    count = len(before["doc"].entities)
    destination = tmp_path / "preview.dxf"
    if existing_file:
        destination.write_bytes(b"existing drawing")

    preview = payload(call("cad_create_2bhk_floorplan", title="Preview", dry_run=True, out_dxf=str(destination)))

    assert preview["dry_run"] is True
    assert preview["summary"]["title"] == "Preview"
    assert server._STATE == before
    if existing_file:
        assert destination.read_bytes() == b"existing drawing"
    else:
        assert not destination.exists()

    undo = payload(call("cad_undo_last"))
    assert undo["undone"] is True and undo["verified"] is True
    assert (undo["entities_before"], undo["entities_after"], undo["delta"]) == (count, 1, 1 - count)
    assert server._STATE["doc"] == original
    assert payload(call("cad_undo_last"))["undone"] is False


@pytest.mark.parametrize(("tool", "arguments", "detail"), [
    ("unknown_tool", {}, "unknown_tool"),
    ("cad_export_sheet_svg", {}, "out_svg"),
    ("cad_create_2bhk_floorplan", {"width_mm": 1, "dry_run": True}, "7000"),
])
def test_tool_failure_returns_error_content(tool: str, arguments: dict[str, Any], detail: str) -> None:
    before = deepcopy(server._STATE)
    result = call(tool, **arguments)
    assert result["isError"] is True
    assert result["content"][0]["type"] == "text"
    assert detail in result["content"][0]["text"]
    assert server._STATE == before


def test_stdio_continues_after_protocol_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = [
        "{",
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "unknown_method"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
    ]
    output = StringIO()
    monkeypatch.setattr(server.sys, "stdin", StringIO("\n".join(requests) + "\n"))
    monkeypatch.setattr(server.sys, "stdout", output)
    assert server.serve_stdio() == 0
    parse_error, method_error, pong = map(json.loads, output.getvalue().splitlines())
    assert parse_error == {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
    assert method_error == {
        "jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "Method not found: unknown_method"},
    }
    assert pong == {"jsonrpc": "2.0", "id": 2, "result": {}}
