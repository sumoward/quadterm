"""Turn Textual key names back into the bytes a terminal program expects."""

from __future__ import annotations

from textual.keys import key_to_character

_CURSOR = {"up": "A", "down": "B", "right": "C", "left": "D", "home": "H", "end": "F"}
_TILDE = {
    "insert": 2,
    "delete": 3,
    "pageup": 5,
    "pagedown": 6,
    "f5": 15,
    "f6": 17,
    "f7": 18,
    "f8": 19,
    "f9": 20,
    "f10": 21,
    "f11": 23,
    "f12": 24,
}
_FUNCTION = {"f1": "P", "f2": "Q", "f3": "R", "f4": "S"}
_CONTROL = {
    "space": "\x00",
    "@": "\x00",
    "at": "\x00",
    "left_square_bracket": "\x1b",
    "backslash": "\x1c",
    "right_square_bracket": "\x1d",
    "circumflex_accent": "\x1e",
    "underscore": "\x1f",
}
# Textual's own short names, which its key_to_character does not all reverse.
_RENAMED = {
    "slash": "/",
    "backslash": "\\",
    "at": "@",
    "minus": "-",
    "plus": "+",
    "underscore": "_",
}
_PLAIN = {"enter": "\r", "tab": "\t", "escape": "\x1b", "backspace": "\x7f", "space": " "}


def encode_key(key: str, character: str | None, app_cursor: bool = False) -> str:
    """Return the input for a key press, or "" for keys with no terminal encoding."""
    *modifiers, name = key.split("+") if key != "+" else ["+"]
    shift, alt, ctrl = ("shift" in modifiers, "alt" in modifiers, "ctrl" in modifiers)
    modifier = 1 + shift + 2 * alt + 4 * ctrl

    if name in _CURSOR:
        if modifier > 1:
            return f"\x1b[1;{modifier}{_CURSOR[name]}"
        return ("\x1bO" if app_cursor else "\x1b[") + _CURSOR[name]
    if name in _TILDE:
        suffix = f";{modifier}" if modifier > 1 else ""
        return f"\x1b[{_TILDE[name]}{suffix}~"
    if name in _FUNCTION:
        return f"\x1b[1;{modifier}{_FUNCTION[name]}" if modifier > 1 else "\x1bO" + _FUNCTION[name]
    if name == "enter" and modifiers:
        # Copilot CLI and friends read these as "new line" rather than "send".
        return "\n" if ctrl else "\x1b\r"
    if name == "tab" and shift:
        return "\x1b[Z"
    if name == "backspace" and ctrl:
        return "\x08"
    prefix = "\x1b" if alt else ""
    if ctrl:
        if len(name) == 1 and name.isalpha():
            return prefix + chr(ord(name.lower()) - 96)
        return prefix + _CONTROL[name] if name in _CONTROL else ""
    if name in _PLAIN:
        return prefix + _PLAIN[name]
    if alt and not character and len(name) > 1:
        character = _RENAMED.get(name) or key_to_character(name)
    if character and character.isprintable():
        return prefix + character
    if len(name) == 1:
        return prefix + (name.upper() if shift else name)
    return ""
