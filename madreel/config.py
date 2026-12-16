"""This machine's madreel settings: where its programs are.

A manifest is committed and names no path on anyone's machine, so where Godot
is installed lives here, in a small JSON file in the user's config folder:

    Windows  %APPDATA%\\madreel\\config.json
    macOS    ~/Library/Application Support/madreel/config.json
    other    $XDG_CONFIG_HOME/madreel/config.json (~/.config by default)

`MADREEL_CONFIG` names another file, which the tests use. The desk's Setup
screen writes it; nothing else does. The environment still wins over it, so
`MADREEL_GODOT` set in a shell overrides the saved path for that shell.
"""

import json
import os
import sys

TOOL_KEYS = ("godot", "ffmpeg", "ffprobe")


def location():
    given = os.environ.get("MADREEL_CONFIG")
    if given:
        return given
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "madreel", "config.json")


def load():
    path = location()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def tool(name):
    """The saved path for a program, or None."""
    value = (load().get("tools") or {}).get(name)
    return value if isinstance(value, str) and value else None


def set_tool(name, value):
    """Save (or, with an empty value, forget) where a program is."""
    if name not in TOOL_KEYS:
        raise ValueError("madreel keeps no path for %r" % name)
    data = load()
    tools = dict(data.get("tools") or {})
    if value:
        tools[name] = value
    else:
        tools.pop(name, None)
    data["tools"] = tools
    path = location()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temp, path)
    return path
