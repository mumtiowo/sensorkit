"""PreToolUse hook: block agent writes to files that decide or record test results.

Kiro passes the tool call as JSON on stdin. Exit code 2 blocks the call and the
stderr message is shown to the agent. Steering alone cannot guarantee the agent
never edits these files; this hook enforces it, and contract hashes detect any
change that slips through.

Developers can bypass it deliberately with SENSORKIT_UNLOCK_CORE=1.
"""

from __future__ import annotations

import json
import os
import re
import sys

B = r"""(^|[\\/\s'"=(])"""  # path boundary: start, separator, whitespace, quote
E = r"""([\\/\s'")]|$)"""
PROTECTED = [
    (B + r"\.sensorkit" + E, "locked contracts, the ledger and test evidence"),
    (B + r"sensorkit[\\/](core|sim|mcp_server|dashboard)" + E, "the SensorKit measurement and verdict code"),
    (B + r"sensorkit[\\/]firmware" + E, "the SensorKit device protocol library"),
    (B + r"sensorkit\.rig\.json" + E, "the rig profile (which camera and device are trusted)"),
    (B + r"\.kiro[\\/]hooks" + E, "the hooks that enforce these rules"),
    (B + r"scripts[\\/]kiro_hooks" + E, "the hooks that enforce these rules"),
]
WRITE_TOOL_WORDS = ("write", "replace", "create", "delete", "edit", "append", "rename", "move", "relocate", "patch", "insert")
WRITE_VERBS = re.compile(
    r"(>|\bset-content\b|\badd-content\b|\bout-file\b|\bremove-item\b|\brm\b|\bdel\b|\bmv\b|\bmove\b|\bcp\b|\bcopy\b|"
    r"\bcopy-item\b|\bmove-item\b|\bren\b|\brename\b|\bsed\s+-i\b|\btruncate\b|\bchmod\b|\battrib\b|\bicacls\b|"
    r"\bwrite_text\b|\bwrite_bytes\b|open\([^)]*['\"][wax])",
    re.IGNORECASE,
)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


PATH_KEYS = re.compile(r"(path|file|target|dest|source|src|dir|folder|name)", re.IGNORECASE)


def path_values(value):
    """Strings under path-like keys (path, targetFile, destinationPath, ...), at any depth."""
    if isinstance(value, dict):
        for key, v in value.items():
            if isinstance(v, str) and PATH_KEYS.search(str(key)):
                yield v
            elif isinstance(v, (dict, list)):
                yield from path_values(v)
    elif isinstance(value, list):
        for v in value:
            yield from path_values(v)


def check(event: dict) -> str | None:
    if not isinstance(event, dict):
        # A payload that is valid JSON but not an object tells us nothing about
        # the tool call, so there is nothing to allow or block.
        return None
    tool = str(event.get("tool_name", ""))
    tool_input = event.get("tool_input", {})
    name = tool.lower()
    is_shell = any(word in name for word in ("shell", "bash", "pwsh", "command", "execute"))
    is_write = any(word in name for word in WRITE_TOOL_WORDS)
    if not (is_shell or is_write):
        return None  # reads, searches and MCP queries are always allowed
    # File tools: only the target path matters, not the content being written.
    values = strings(tool_input) if is_shell else path_values(tool_input)
    for text in values:
        for pattern, what in PROTECTED:
            if not re.search(pattern, text.replace("\\\\", "\\"), re.IGNORECASE):
                continue
            if is_shell and not WRITE_VERBS.search(text):
                continue  # reading evidence through the shell is fine
            return (
                f"SensorKit blocked {tool}: it would modify {what}. "
                "Fix the firmware in apps/<app>/firmware/ instead. A test requirement can only change through a new "
                "contract version that the developer approves."
            )
    return None


def main() -> int:
    if os.environ.get("SENSORKIT_UNLOCK_CORE") == "1":
        return 0
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    message = check(event)
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
