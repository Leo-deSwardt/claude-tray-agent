"""Manages the global show/hide hotkey: loading/saving the user's choice
and (re)registering it with the `keyboard` library. No UI code lives here.
"""
import json
import os

import keyboard

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "hotkey.json")
DEFAULT_HOTKEY = "page up"

_current_hotkey = None
_callback = None


def _load_saved() -> str:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f).get("hotkey", DEFAULT_HOTKEY)
    except (OSError, ValueError):
        return DEFAULT_HOTKEY


def _save(key: str):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"hotkey": key}, f)
    except OSError:
        pass


def register(callback):
    """Register the saved (or default) hotkey. Call once at startup."""
    global _current_hotkey, _callback
    _callback = callback
    _current_hotkey = _load_saved()
    try:
        keyboard.add_hotkey(_current_hotkey, callback)
    except Exception:
        _current_hotkey = DEFAULT_HOTKEY
        keyboard.add_hotkey(_current_hotkey, callback)


def current() -> str:
    return _current_hotkey or DEFAULT_HOTKEY


def capture_and_set() -> str:
    """Blocks until the user presses a key or combo, then makes it the new
    hotkey (unless it's Esc, which cancels, or the same key as before).
    Call from a background thread."""
    global _current_hotkey
    new_key = keyboard.read_hotkey(suppress=False)
    if new_key in ("esc", _current_hotkey):
        return _current_hotkey

    keyboard.add_hotkey(new_key, _callback)  # raises before we touch the old one
    try:
        keyboard.remove_hotkey(_current_hotkey)
    except Exception:
        pass
    _current_hotkey = new_key
    _save(new_key)
    return new_key
