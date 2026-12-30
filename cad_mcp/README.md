# Cad-Lab MCP quickstart

The client starts `python -m cad_mcp` as a local stdio process. Each process owns its active drawing and undo history. Use the same connection to create, inspect, and undo a drawing.

## Connect a client

Use Python 3.12 with the repository root (the directory containing `cad_mcp/`) on its import path. The [repository example](mcp_config.example.json) sets the working directory with `cwd`. The following configuration uses the same module entry point and sets Python's import path explicitly so the client can launch from another directory. Replace both absolute paths with local values.

```json
{
  "mcpServers": {
    "cad-lab": {
      "command": "/absolute/path/to/python",
      "args": ["-m", "cad_mcp"],
      "env": {
        "PYTHONPATH": "/absolute/path/to/Cad-Lab"
      }
    }
  }
}
```

| Client | Where to add `cad-lab` |
| --- | --- |
| Claude Desktop | Open the desktop app's developer settings and edit its MCP configuration. |
| Claude Code | Add the entry to `.mcp.json` in the project root. |
| Cursor | Open the project's `.cursor/mcp.json` or the MCP configuration from Cursor settings. |
| Antigravity | Open the MCP server manager and use its custom server configuration. In a form-based editor, enter the command, arguments, and environment variable shown above. |

If your client supports `cwd`, you can instead set it to the repository root as in the example and omit `env`. Merge `cad-lab` into any existing `mcpServers` entries, then reload the server connection or restart the client. Use absolute paths for file arguments such as `out_dxf`, since clients can launch with different working directories. If Python reports `No module named cad_mcp`, check that `PYTHONPATH` points to the directory **containing** the package.

## Check the connection and preview a drawing

1. Open the client's tool list. `cad-lab` should expose 14 tools, including `cad_create_2bhk_floorplan` and `cad_undo_last`.
2. Ask the client to call `cad_create_2bhk_floorplan` with `{"dry_run": true}`. Inspect the returned summary, room schedule, and validation. A preview preserves the active drawing, its undo history, and any requested DXF destination.
3. To keep the plan, call the same tool with `{"out_dxf": "/absolute/path/to/new-plan.dxf"}`. Choose a fresh output filename. Call `cad_validate_drawing` with `{}` to inspect the active drawing.
4. Call `cad_undo_last` with `{}` on the same connection. A successful rollback reports `undone`, `verified`, and the before/after entity counts. Undo restores the in-memory drawing only. The exported DXF stays on disk.
