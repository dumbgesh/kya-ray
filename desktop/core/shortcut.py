"""
desktop/core/shortcut.py - Shortcut representation, parsing, normalization, and validation.

Maps human-readable shortcut strings (e.g., "Ctrl + Alt + Space") and Qt key events
to Windows RegisterHotKey modifier bitmasks and Virtual-Key (VK) codes.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


# Win32 RegisterHotKey modifier flags
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Canonical modifier order and Win32 bitmask mapping
_MODIFIER_ALIASES: Dict[str, Tuple[str, int]] = {
    "ctrl": ("Ctrl", MOD_CONTROL),
    "control": ("Ctrl", MOD_CONTROL),
    "alt": ("Alt", MOD_ALT),
    "shift": ("Shift", MOD_SHIFT),
    "win": ("Win", MOD_WIN),
    "windows": ("Win", MOD_WIN),
    "meta": ("Win", MOD_WIN),
    "super": ("Win", MOD_WIN),
}

_CANONICAL_MODIFIER_ORDER = [
    ("Ctrl", MOD_CONTROL),
    ("Alt", MOD_ALT),
    ("Shift", MOD_SHIFT),
    ("Win", MOD_WIN),
]

# Virtual-Key codes for supported non-modifier primary keys
_NAMED_KEYS: Dict[str, Tuple[str, int]] = {
    "space": ("Space", 0x20),
    "spacebar": ("Space", 0x20),
    "enter": ("Enter", 0x0D),
    "return": ("Enter", 0x0D),
    "tab": ("Tab", 0x09),
    "backspace": ("Backspace", 0x08),
    "insert": ("Insert", 0x2D),
    "ins": ("Insert", 0x2D),
    "delete": ("Delete", 0x2E),
    "del": ("Delete", 0x2E),
    "home": ("Home", 0x24),
    "end": ("End", 0x23),
    "pageup": ("PageUp", 0x21),
    "pgup": ("PageUp", 0x21),
    "pagedown": ("PageDown", 0x22),
    "pgdn": ("PageDown", 0x22),
    "up": ("Up", 0x26),
    "down": ("Down", 0x28),
    "left": ("Left", 0x25),
    "right": ("Right", 0x27),
    "minus": ("-", 0xBD),
    "-": ("-", 0xBD),
    "equal": ("=", 0xBB),
    "=": ("=", 0xBB),
    "[": ("[", 0xDB),
    "]": ("]", 0xDD),
    "\\": ("\\", 0xDC),
    ";": (";", 0xBA),
    "'": ("'", 0xDE),
    ",": (",", 0xBC),
    ".": (".", 0xBE),
    "/": ("/", 0xBF),
    "`": ("`", 0xC0),
}

# Letters A-Z (VK_A = 0x41 .. VK_Z = 0x5A)
for _code in range(ord("A"), ord("Z") + 1):
    _ch = chr(_code)
    _NAMED_KEYS[_ch.lower()] = (_ch, _code)

# Digits 0-9 (VK_0 = 0x30 .. VK_9 = 0x39)
for _code in range(ord("0"), ord("9") + 1):
    _ch = chr(_code)
    _NAMED_KEYS[_ch] = (_ch, _code)

# Function keys F1-F24 (VK_F1 = 0x70 .. VK_F24 = 0x87)
for _fn in range(1, 25):
    _NAMED_KEYS[f"f{_fn}"] = (f"F{_fn}", 0x6F + _fn)

# Reverse VK -> canonical key name for Qt nativeVirtualKey fallback
_VK_TO_NAME: Dict[int, str] = {}
for _alias, (_canon, _vk) in _NAMED_KEYS.items():
    if _vk not in _VK_TO_NAME:
        _VK_TO_NAME[_vk] = _canon

_DISALLOWED_KEYS = {
    "esc": "Escape is reserved for dismissing Kya-Ray.",
    "escape": "Escape is reserved for dismissing Kya-Ray.",
    "printscreen": "PrintScreen is reserved by Windows.",
    "prtsc": "PrintScreen is reserved by Windows.",
    "snapshot": "PrintScreen is reserved by Windows.",
    "capslock": "CapsLock cannot be used as a global shortcut key.",
    "numlock": "NumLock cannot be used as a global shortcut key.",
    "scrolllock": "ScrollLock cannot be used as a global shortcut key.",
    "pause": "Pause/Break cannot be used as a global shortcut key.",
}

DEFAULT_SHORTCUT_STRING = "Ctrl + Alt + Space"


class ShortcutValidationError(ValueError):
    """Raised when a shortcut string or key event cannot be used as a global hotkey."""


@dataclass(frozen=True)
class ShortcutSpec:
    """Normalized representation of a Windows global shortcut."""

    modifiers: int
    vk: int
    key_name: str
    display_name: str


def format_shortcut(modifiers: int, key_name: str) -> str:
    """Formats a modifier bitmask and canonical key name into a normalized string."""
    parts: List[str] = [
        label for label, bit in _CANONICAL_MODIFIER_ORDER if modifiers & bit
    ]
    parts.append(key_name)
    return " + ".join(parts)


def parse_shortcut(shortcut_text: str) -> ShortcutSpec:
    """
    Parses, normalizes, and validates a shortcut string such as 'Ctrl + Alt + Space'.
    Raises ShortcutValidationError on invalid, bare, or reserved combinations.
    """
    if not isinstance(shortcut_text, str) or not shortcut_text.strip():
        raise ShortcutValidationError("Shortcut cannot be empty.")

    tokens = [tok.strip() for tok in shortcut_text.split("+") if tok.strip()]
    if not tokens:
        raise ShortcutValidationError("Shortcut cannot be empty.")

    modifiers = 0
    primary_key: Optional[Tuple[str, int]] = None

    for token in tokens:
        lower = token.lower().replace(" ", "")
        if lower in _MODIFIER_ALIASES:
            _, bit = _MODIFIER_ALIASES[lower]
            modifiers |= bit
            continue

        if lower in _DISALLOWED_KEYS:
            raise ShortcutValidationError(_DISALLOWED_KEYS[lower])

        if lower in _NAMED_KEYS:
            if primary_key is not None:
                raise ShortcutValidationError(
                    "Shortcut must contain only one non-modifier key."
                )
            primary_key = _NAMED_KEYS[lower]
            continue

        raise ShortcutValidationError(f"Unsupported key in shortcut: '{token}'.")

    if primary_key is None:
        raise ShortcutValidationError(
            "Shortcut must include a primary key in addition to modifier keys."
        )

    if modifiers == 0:
        raise ShortcutValidationError(
            "Shortcut must include at least one modifier key (Ctrl, Alt, Shift, or Win)."
        )

    key_name, vk = primary_key

    # Guard against OS-reserved or high-risk combinations
    if modifiers == (MOD_CONTROL | MOD_ALT) and vk == 0x2E:  # Ctrl + Alt + Delete
        raise ShortcutValidationError("Ctrl + Alt + Delete is reserved by Windows.")
    if modifiers == MOD_WIN and key_name.lower() == "l":  # Win + L
        raise ShortcutValidationError("Win + L is reserved by Windows.")

    display_name = format_shortcut(modifiers, key_name)
    return ShortcutSpec(
        modifiers=modifiers,
        vk=vk,
        key_name=key_name,
        display_name=display_name,
    )


def shortcut_from_qt_key(
    qt_key: int,
    qt_modifiers_int: int,
    native_vk: int = 0,
) -> ShortcutSpec:
    """
    Converts a Qt keyPressEvent (key, int(modifiers), nativeVirtualKey) into a ShortcutSpec.

    Note on AltGr / non-US layouts:
    Windows synthesizes AltGr as Ctrl + Alt. When both ControlModifier and AltModifier are
    active, callers should be aware that physical AltGr produces Ctrl + Alt.
    Uses native_vk as a fallback for layout-specific OEM keys when Qt key mapping is ambiguous.
    """
    from PySide6.QtCore import Qt

    # Ignore pure modifier presses
    modifier_qt_keys = {
        int(Qt.Key.Key_Control),
        int(Qt.Key.Key_Shift),
        int(Qt.Key.Key_Alt),
        int(Qt.Key.Key_AltGr),
        int(Qt.Key.Key_Meta),
    }
    if qt_key in modifier_qt_keys:
        raise ShortcutValidationError("Press a primary key together with modifier keys.")

    mods = 0
    if qt_modifiers_int & Qt.KeyboardModifier.ControlModifier.value:
        mods |= MOD_CONTROL
    if qt_modifiers_int & Qt.KeyboardModifier.AltModifier.value:
        mods |= MOD_ALT
    if qt_modifiers_int & Qt.KeyboardModifier.ShiftModifier.value:
        mods |= MOD_SHIFT
    if qt_modifiers_int & Qt.KeyboardModifier.MetaModifier.value:
        mods |= MOD_WIN

    if mods == 0:
        raise ShortcutValidationError(
            "Shortcut must include at least one modifier key (Ctrl, Alt, Shift, or Win)."
        )

    qt_key_map: Dict[int, str] = {
        int(Qt.Key.Key_Space): "Space",
        int(Qt.Key.Key_Return): "Enter",
        int(Qt.Key.Key_Enter): "Enter",
        int(Qt.Key.Key_Tab): "Tab",
        int(Qt.Key.Key_Backspace): "Backspace",
        int(Qt.Key.Key_Insert): "Insert",
        int(Qt.Key.Key_Delete): "Delete",
        int(Qt.Key.Key_Home): "Home",
        int(Qt.Key.Key_End): "End",
        int(Qt.Key.Key_PageUp): "PageUp",
        int(Qt.Key.Key_PageDown): "PageDown",
        int(Qt.Key.Key_Up): "Up",
        int(Qt.Key.Key_Down): "Down",
        int(Qt.Key.Key_Left): "Left",
        int(Qt.Key.Key_Right): "Right",
        int(Qt.Key.Key_Escape): "Escape",
    }

    key_name: Optional[str] = qt_key_map.get(qt_key)
    if key_name is None and int(Qt.Key.Key_A) <= qt_key <= int(Qt.Key.Key_Z):
        key_name = chr(ord("A") + (qt_key - int(Qt.Key.Key_A)))
    elif key_name is None and int(Qt.Key.Key_0) <= qt_key <= int(Qt.Key.Key_9):
        key_name = chr(ord("0") + (qt_key - int(Qt.Key.Key_0)))
    elif key_name is None and int(Qt.Key.Key_F1) <= qt_key <= int(Qt.Key.Key_F24):
        key_name = f"F{1 + (qt_key - int(Qt.Key.Key_F1))}"
    elif key_name is None and native_vk in _VK_TO_NAME:
        key_name = _VK_TO_NAME[native_vk]

    if not key_name:
        raise ShortcutValidationError("Unsupported key combination.")

    return parse_shortcut(format_shortcut(mods, key_name))
