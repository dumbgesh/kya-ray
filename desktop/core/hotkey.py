"""
desktop/core/hotkey.py - Native Windows global hotkey manager and on-demand Escape listener.

Uses Windows RegisterHotKey / UnregisterHotKey integrated with PySide6 via
QAbstractNativeEventFilter for customizable global activation shortcuts.
Uses a lightweight, on-demand pynput listener for global Escape dismissal ONLY
while the assistant bubble is visible.
"""

import ctypes
from ctypes import wintypes
import sys
from typing import Callable, Optional, Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QThread
from PySide6.QtWidgets import QApplication, QWidget

from desktop.core.shortcut import (
    DEFAULT_SHORTCUT_STRING,
    MOD_NOREPEAT,
    ShortcutSpec,
    ShortcutValidationError,
    parse_shortcut,
)

WM_HOTKEY = 0x0312
ERROR_HOTKEY_ALREADY_REGISTERED = 1409


def _load_user32():
    """Loads user32.dll with use_last_error=True and explicit 64-bit safe signatures."""
    if sys.platform != "win32":
        return None
    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.RegisterHotKey.argtypes = [
        wintypes.HWND,
        ctypes.c_int,
        wintypes.UINT,
        wintypes.UINT,
    ]
    dll.RegisterHotKey.restype = wintypes.BOOL
    dll.UnregisterHotKey.argtypes = [
        wintypes.HWND,
        ctypes.c_int,
    ]
    dll.UnregisterHotKey.restype = wintypes.BOOL
    return dll


def format_win32_hotkey_error(err_code: int, shortcut_display: str) -> str:
    """Formats a Win32 RegisterHotKey error code into a clear user-facing message."""
    if err_code == ERROR_HOTKEY_ALREADY_REGISTERED:
        return (
            f"'{shortcut_display}' is already registered by Windows or another application. "
            "Please choose a different shortcut."
        )
    if err_code == 87:  # ERROR_INVALID_PARAMETER
        return f"'{shortcut_display}' is not supported by Windows RegisterHotKey."
    return f"Failed to register '{shortcut_display}' (Windows error {err_code})."


class _HotkeyNativeEventFilter(QAbstractNativeEventFilter):
    """Receives WM_HOTKEY messages from the Qt Windows message pump."""

    def __init__(self, target_hwnd: int, on_wm_hotkey: Callable[[int], None]):
        super().__init__()
        self._target_hwnd = target_hwnd
        self._on_wm_hotkey = on_wm_hotkey

    def nativeEventFilter(self, eventType, message):
        if bytes(eventType) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.hWnd or 0) == self._target_hwnd:
                self._on_wm_hotkey(int(msg.wParam))
                return True, 0
        return False, 0


class HotkeyManager:
    """
    Manages a single customizable global shortcut via Win32 RegisterHotKey
    on the Qt GUI main thread.
    """

    def __init__(
        self,
        on_trigger: Optional[Callable[[int], None]] = None,
        qapp: Optional[QApplication] = None,
        user32_dll=None,
    ):
        self.on_trigger = on_trigger
        self._qapp = qapp or QApplication.instance()
        self._user32 = user32_dll if user32_dll is not None else _load_user32()

        self._host_widget: Optional[QWidget] = None
        self._hwnd: Optional[int] = None
        self._event_filter: Optional[_HotkeyNativeEventFilter] = None

        self._active_id: Optional[int] = None
        self._active_spec: Optional[ShortcutSpec] = None
        self._next_id: int = 100
        self._run_counter: int = 0

    @property
    def active_shortcut(self) -> str:
        """Returns the currently active normalized shortcut string, or empty if unregistered."""
        return self._active_spec.display_name if self._active_spec else ""

    @property
    def is_registered(self) -> bool:
        """Returns True if a global shortcut is currently registered."""
        return self._active_id is not None and self._active_spec is not None

    def is_alive(self) -> bool:
        """Backward-compatible status check indicating whether the hotkey manager is active."""
        return self.is_registered

    def reset(self):
        """No-op kept for interface compatibility; MOD_NOREPEAT handles repeat suppression."""
        return

    def _assert_gui_thread(self):
        app = self._qapp or QApplication.instance()
        if app is not None and QThread.currentThread() != app.thread():
            raise RuntimeError(
                "HotkeyManager registration operations must run on the Qt GUI main thread."
            )

    def _ensure_host_and_filter(self):
        if self._qapp is None:
            self._qapp = QApplication.instance()
        if self._qapp is None:
            raise RuntimeError("QApplication must exist before starting HotkeyManager.")

        if self._host_widget is None:
            self._host_widget = QWidget()
            self._host_widget.setObjectName("KyaRayHotkeyHost")
            self._hwnd = int(self._host_widget.winId())

        if self._event_filter is None:
            self._event_filter = _HotkeyNativeEventFilter(
                target_hwnd=self._hwnd,
                on_wm_hotkey=self._handle_wm_hotkey,
            )
            self._qapp.installNativeEventFilter(self._event_filter)

    def _handle_wm_hotkey(self, hotkey_id: int):
        if self._active_id is None or hotkey_id != self._active_id:
            return
        self._run_counter += 1
        run_id = self._run_counter
        if self.on_trigger:
            self.on_trigger(run_id)

    def _register_win32(self, hotkey_id: int, spec: ShortcutSpec) -> Tuple[bool, int]:
        if self._user32 is None:
            return False, 0
        ctypes.set_last_error(0)
        ok = bool(
            self._user32.RegisterHotKey(
                self._hwnd,
                hotkey_id,
                spec.modifiers | MOD_NOREPEAT,
                spec.vk,
            )
        )
        err = 0 if ok else ctypes.get_last_error()
        return ok, err

    def _unregister_win32(self, hotkey_id: int) -> Tuple[bool, int]:
        if self._user32 is None or self._hwnd is None:
            return True, 0
        ctypes.set_last_error(0)
        ok = bool(self._user32.UnregisterHotKey(self._hwnd, hotkey_id))
        err = 0 if ok else ctypes.get_last_error()
        return ok, err

    def start(self, shortcut_text: str = DEFAULT_SHORTCUT_STRING) -> Tuple[bool, str]:
        """
        Initializes the hidden HWND, installs the native event filter,
        and registers the initial global shortcut.
        Returns (True, "") on success, or (False, error_message) on failure.
        """
        self._assert_gui_thread()
        self._ensure_host_and_filter()

        if self._active_id is not None:
            return True, ""

        try:
            spec = parse_shortcut(shortcut_text)
        except ShortcutValidationError as exc:
            return False, str(exc)

        hotkey_id = self._next_id
        self._next_id += 1
        ok, err = self._register_win32(hotkey_id, spec)
        if not ok:
            return False, format_win32_hotkey_error(err, spec.display_name)

        self._active_id = hotkey_id
        self._active_spec = spec
        return True, ""

    def rebind(
        self,
        shortcut_text: str,
        persist_fn: Optional[Callable[[str], str]] = None,
    ) -> Tuple[bool, str]:
        """
        Atomically replaces the active shortcut:
        1. Parse and validate the requested shortcut.
        2. Register the new shortcut with a fresh ID.
        3. Persist the new preference (if persist_fn provided); roll back new ID if persistence fails.
        4. Unregister the previous shortcut and update active state.
        """
        self._assert_gui_thread()
        self._ensure_host_and_filter()

        try:
            new_spec = parse_shortcut(shortcut_text)
        except ShortcutValidationError as exc:
            return False, str(exc)

        if self._active_spec == new_spec and self._active_id is not None:
            if persist_fn is not None:
                try:
                    persist_fn(new_spec.display_name)
                except Exception as exc:
                    return False, f"Could not save shortcut preference: {exc}"
            return True, ""

        old_id = self._active_id
        new_id = self._next_id
        self._next_id += 1

        ok, err = self._register_win32(new_id, new_spec)
        if not ok:
            return False, format_win32_hotkey_error(err, new_spec.display_name)

        if persist_fn is not None:
            try:
                persist_fn(new_spec.display_name)
            except Exception as exc:
                # Roll back new registration so active registration matches saved preference
                self._unregister_win32(new_id)
                return False, f"Could not save shortcut preference: {exc}"

        if old_id is not None:
            unreg_ok, unreg_err = self._unregister_win32(old_id)
            if not unreg_ok:
                print(
                    f"[Warning] Failed to unregister previous hotkey id={old_id} (err={unreg_err}).",
                    flush=True,
                )

        self._active_id = new_id
        self._active_spec = new_spec
        return True, ""

    def stop(self):
        """Unregisters the active hotkey, removes the native event filter, and destroys the hidden HWND."""
        self._assert_gui_thread()

        if self._active_id is not None:
            unreg_ok, unreg_err = self._unregister_win32(self._active_id)
            if not unreg_ok:
                print(
                    f"[Warning] UnregisterHotKey failed during shutdown (err={unreg_err}).",
                    flush=True,
                )
            self._active_id = None
            self._active_spec = None

        if self._event_filter is not None and self._qapp is not None:
            try:
                self._qapp.removeNativeEventFilter(self._event_filter)
            except Exception as exc:
                print(f"[Warning] Error removing native event filter: {exc}", flush=True)
            self._event_filter = None

        if self._host_widget is not None:
            try:
                self._host_widget.close()
                self._host_widget.deleteLater()
            except Exception as exc:
                print(f"[Warning] Error closing hotkey host widget: {exc}", flush=True)
            self._host_widget = None
            self._hwnd = None


class EscapeDismissListener:
    """
    Lightweight, on-demand global Escape listener active ONLY while the assistant bubble is visible.
    Does not register bare Escape with RegisterHotKey (which would block Escape system-wide)
    and does not retain a permanent low-level hook when the bubble is hidden.
    """

    def __init__(self, on_dismiss: Optional[Callable[[], None]] = None):
        self.on_dismiss = on_dismiss
        self._listener = None

    def is_active(self) -> bool:
        """Returns True if the temporary Escape listener is currently running."""
        return self._listener is not None and self._listener.is_alive()

    def start(self):
        """Starts the temporary Escape listener if not already active."""
        if self.is_active():
            return
        try:
            from pynput import keyboard

            def _on_release(key):
                if key == keyboard.Key.esc and self.on_dismiss:
                    self.on_dismiss()

            self._listener = keyboard.Listener(on_release=_on_release)
            self._listener.start()
        except Exception as exc:
            print(f"[Warning] Could not start on-demand Escape listener: {exc}", flush=True)
            self._listener = None

    def stop(self):
        """Immediately stops and releases the temporary Escape listener."""
        if self._listener is not None:
            try:
                if self._listener.is_alive():
                    self._listener.stop()
            except Exception as exc:
                print(f"[Warning] Error stopping Escape listener: {exc}", flush=True)
            finally:
                self._listener = None
