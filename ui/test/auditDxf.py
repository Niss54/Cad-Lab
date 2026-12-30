"""Audit an exported R2000 drawing and send ezdxf's serialization back to the Node test."""
import io
import sys

import ezdxf

drawing = ezdxf.read(io.StringIO(sys.stdin.read()))
if drawing.dxfversion != "AC1015":
    raise SystemExit(f"Expected R2000, got {drawing.dxfversion}")
audit = drawing.audit()
if audit.errors or audit.fixes:
    raise SystemExit("\n".join(item.message for item in [*audit.errors, *audit.fixes]))
drawing.write(sys.stdout)
