"""
Comprehensive tests for Issue #12: Customizable Global Keyboard Shortcuts.

Covers:
- Shortcut parsing, normalization, and invalid shortcut rejection
- PreferencesManager persistence, unrelated-key preservation, and corruption fallback
- HotkeyManager registration, 1409 conflict handling, atomic rebind, persistence rollback
- WM_HOTKEY native event filter dispatch and clean shutdown
- EscapeDismissListener lifecycle with KyaRayApplication
- AppOrchestrator startup registration failure handling
- KeySequenceRecorder and SettingsWindow UI behavior
"""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from desktop.app import KyaRayApplication
from desktop.core.hotkey import (
    ERROR_HOTKEY_ALREADY_REGISTERED,
    EscapeDismissListener,
    HotkeyManager,
    WM_HOTKEY,
)
from desktop.core.orchestrator import AppOrchestrator
from desktop.core.shortcut import (
    DEFAULT_SHORTCUT_STRING,
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    ShortcutValidationError,
    parse_shortcut,
    shortcut_from_qt_key,
)
from desktop.ui.bubble import AssistantBubbleWindow
from desktop.ui.components import KeySequenceRecorder
from desktop.ui.settings_window import SettingsWindow
from desktop.utils.preferences import PreferencesManager

app = QApplication.instance() or QApplication(sys.argv[:1])


class FakeUser32:
    """Deterministic fake user32.dll for testing RegisterHotKey / UnregisterHotKey."""

    def __init__(self):
        self.registrations = {}  # (hwnd, id) -> (mods, vk)
        self.calls = []
        self.fail_next_with = None  # optional Win32 error code

    def RegisterHotKey(self, hwnd, hid, mods, vk):
        self.calls.append(("register", hwnd, hid, mods, vk))
        if self.fail_next_with is not None:
            err = self.fail_next_with
            self.fail_next_with = None
            ctypes.set_last_error(err)
            return 0

        # Check conflict across any existing registration with same (mods without NOREPEAT, vk)
        base_mods = mods & ~MOD_NOREPEAT
        for (existing_hwnd, existing_id), (ex_mods, ex_vk) in self.registrations.items():
            if (existing_hwnd, existing_id) != (hwnd, hid) and (ex_mods & ~MOD_NOREPEAT) == base_mods and ex_vk == vk:
                ctypes.set_last_error(ERROR_HOTKEY_ALREADY_REGISTERED)
                return 0

        self.registrations[(hwnd, hid)] = (mods, vk)
        return 1

    def UnregisterHotKey(self, hwnd, hid):
        self.calls.append(("unregister", hwnd, hid))
        if (hwnd, hid) in self.registrations:
            del self.registrations[(hwnd, hid)]
            return 1
        ctypes.set_last_error(1419)
        return 0


class TestShortcutParsing(unittest.TestCase):
    def test_parse_and_normalize(self):
        spec = parse_shortcut("alt + ctrl + space")
        self.assertEqual(spec.display_name, "Ctrl + Alt + Space")
        self.assertEqual(spec.modifiers, MOD_CONTROL | MOD_ALT)
        self.assertEqual(spec.vk, 0x20)

        spec_k = parse_shortcut("shift+control+k")
        self.assertEqual(spec_k.display_name, "Ctrl + Shift + K")
        self.assertEqual(spec_k.modifiers, MOD_CONTROL | MOD_SHIFT)
        self.assertEqual(spec_k.vk, ord("K"))

    def test_reject_invalid_and_bare_shortcuts(self):
        invalid_cases = [
            "",
            "   ",
            "Space",
            "A",
            "Ctrl + Alt",
            "Ctrl + Esc",
            "Ctrl + Alt + Delete",
            "Win + L",
            "Ctrl + PrintScreen",
            "Ctrl + A + B",
            "Ctrl + UnknownKey123",
        ]
        for case in invalid_cases:
            with self.subTest(case=case):
                with self.assertRaises(ShortcutValidationError):
                    parse_shortcut(case)

    def test_qt_key_conversion(self):
        spec = shortcut_from_qt_key(
            int(Qt.Key.Key_K),
            (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier).value,
        )
        self.assertEqual(spec.display_name, "Ctrl + Shift + K")

        with self.assertRaises(ShortcutValidationError):
            shortcut_from_qt_key(int(Qt.Key.Key_A), 0)

        with self.assertRaises(ShortcutValidationError):
            shortcut_from_qt_key(
                int(Qt.Key.Key_Control),
                Qt.KeyboardModifier.ControlModifier.value,
            )


class TestPreferencesManager(unittest.TestCase):
    def test_missing_and_corrupt_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            pref_path = Path(tmp) / "Kya-Ray" / "preferences.json"
            mgr = PreferencesManager(path=pref_path)
            self.assertEqual(mgr.get_shortcut(), DEFAULT_SHORTCUT_STRING)

            # Corrupt JSON
            pref_path.parent.mkdir(parents=True, exist_ok=True)
            pref_path.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(mgr.get_shortcut(), DEFAULT_SHORTCUT_STRING)

            # Invalid shortcut in JSON
            pref_path.write_text(json.dumps({"shortcut": "Space"}), encoding="utf-8")
            self.assertEqual(mgr.get_shortcut(), DEFAULT_SHORTCUT_STRING)

    def test_atomic_save_preserves_unrelated_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            pref_path = Path(tmp) / "Kya-Ray" / "preferences.json"
            pref_path.parent.mkdir(parents=True, exist_ok=True)
            pref_path.write_text(json.dumps({"other_setting": 42}), encoding="utf-8")

            mgr = PreferencesManager(path=pref_path)
            saved = mgr.set_shortcut("shift+ctrl+k")
            self.assertEqual(saved, "Ctrl + Shift + K")

            loaded = json.loads(pref_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["shortcut"], "Ctrl + Shift + K")
            self.assertEqual(loaded["other_setting"], 42)


class TestHotkeyManager(unittest.TestCase):
    def setUp(self):
        self.fake_u32 = FakeUser32()
        self.triggers = []
        self.mgr = HotkeyManager(
            on_trigger=lambda run_id: self.triggers.append(run_id),
            qapp=app,
            user32_dll=self.fake_u32,
        )

    def tearDown(self):
        self.mgr.stop()
        app.processEvents()

    def test_start_and_wm_hotkey_dispatch(self):
        ok, err = self.mgr.start("Ctrl + Alt + Space")
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertTrue(self.mgr.is_registered)
        self.assertEqual(self.mgr.active_shortcut, "Ctrl + Alt + Space")

        # Synthesize a real MSG struct in memory and pass pointer to nativeEventFilter
        msg = wintypes.MSG()
        msg.hWnd = self.mgr._hwnd
        msg.message = WM_HOTKEY
        msg.wParam = self.mgr._active_id
        msg.lParam = 0
        handled, result = self.mgr._event_filter.nativeEventFilter(
            b"windows_generic_MSG",
            ctypes.addressof(msg),
        )
        self.assertTrue(handled)
        self.assertEqual(result, 0)
        self.assertEqual(self.triggers, [1])

    def test_conflict_detection_1409(self):
        self.fake_u32.fail_next_with = ERROR_HOTKEY_ALREADY_REGISTERED
        ok, err = self.mgr.start("Ctrl + Alt + Space")
        self.assertFalse(ok)
        self.assertIn("already registered", err)
        self.assertFalse(self.mgr.is_registered)

    def test_atomic_rebind_and_failed_replacement_preserves_old(self):
        ok, _ = self.mgr.start("Ctrl + Alt + Space")
        self.assertTrue(ok)
        old_id = self.mgr._active_id

        # Successful rebind registers new ID before unregistering old ID
        ok2, err2 = self.mgr.rebind("Ctrl + Shift + K")
        self.assertTrue(ok2)
        self.assertEqual(err2, "")
        self.assertEqual(self.mgr.active_shortcut, "Ctrl + Shift + K")
        new_id = self.mgr._active_id
        self.assertNotEqual(new_id, old_id)

        reg_idx = next(i for i, c in enumerate(self.fake_u32.calls) if c[0] == "register" and c[2] == new_id)
        unreg_idx = next(i for i, c in enumerate(self.fake_u32.calls) if c[0] == "unregister" and c[2] == old_id)
        self.assertLess(reg_idx, unreg_idx)

        # Failed rebind retains previous shortcut
        self.fake_u32.fail_next_with = ERROR_HOTKEY_ALREADY_REGISTERED
        ok3, err3 = self.mgr.rebind("Ctrl + Alt + F9")
        self.assertFalse(ok3)
        self.assertIn("already registered", err3)
        self.assertEqual(self.mgr.active_shortcut, "Ctrl + Shift + K")
        self.assertEqual(self.mgr._active_id, new_id)

    def test_persistence_failure_rolls_back_registration(self):
        ok, _ = self.mgr.start("Ctrl + Alt + Space")
        self.assertTrue(ok)
        old_id = self.mgr._active_id

        def failing_persist(_shortcut):
            raise OSError("Disk full")

        ok2, err2 = self.mgr.rebind("Ctrl + Shift + K", persist_fn=failing_persist)
        self.assertFalse(ok2)
        self.assertIn("Could not save shortcut preference", err2)
        self.assertEqual(self.mgr.active_shortcut, "Ctrl + Alt + Space")
        self.assertEqual(self.mgr._active_id, old_id)
        # Only old registration remains in user32
        self.assertEqual(list(self.fake_u32.registrations.keys()), [(self.mgr._hwnd, old_id)])

    def test_stop_cleans_up_registration_and_filter(self):
        self.mgr.start("Ctrl + Alt + Space")
        self.assertIsNotNone(self.mgr._event_filter)
        self.mgr.stop()
        self.assertFalse(self.mgr.is_registered)
        self.assertIsNone(self.mgr._event_filter)
        self.assertEqual(self.fake_u32.registrations, {})


class TestOrchestratorAndAppLifecycle(unittest.TestCase):
    def test_startup_registration_failure_emits_notice(self):
        notices = []
        fake_u32 = FakeUser32()
        fake_u32.fail_next_with = ERROR_HOTKEY_ALREADY_REGISTERED

        with tempfile.TemporaryDirectory() as tmp:
            prefs = PreferencesManager(path=Path(tmp) / "preferences.json")
            hk = HotkeyManager(qapp=app, user32_dll=fake_u32)
            orch = AppOrchestrator(
                hotkey_manager=hk,
                preferences=prefs,
                on_startup_notice=lambda status, msg: notices.append((status, msg)),
            )
            orch.start(check_prereqs=False)
            self.assertEqual(len(notices), 1)
            self.assertEqual(notices[0][0], "hotkey_conflict")
            self.assertIn("already registered", notices[0][1])
            orch.stop()

    def test_escape_listener_lifecycle_and_shutdown(self):
        mock_orch = MagicMock(spec=AppOrchestrator)
        mock_orch.get_active_shortcut.return_value = DEFAULT_SHORTCUT_STRING
        window = AssistantBubbleWindow()
        app_mgr = KyaRayApplication(qapp=app, orchestrator=mock_orch, window=window)

        with patch.object(app_mgr.escape_listener, "start") as mock_esc_start, \
             patch.object(app_mgr.escape_listener, "stop") as mock_esc_stop:
            app_mgr._on_ui_generating("hello", "-explain", 1)
            self.assertEqual(mock_esc_start.call_count, 1)

            window.dismiss()
            self.assertGreaterEqual(mock_esc_stop.call_count, 1)

            app_mgr.shutdown()
            mock_orch.stop.assert_called_once()
            self.assertGreaterEqual(mock_esc_stop.call_count, 2)

        window.deleteLater()
        app.processEvents()


class TestSettingsUI(unittest.TestCase):
    def test_key_sequence_recorder_and_settings_window(self):
        recorder = KeySequenceRecorder(initial_shortcut="Ctrl + Alt + Space")
        recorded = []
        errors = []
        recorder.shortcut_recorded.connect(recorded.append)
        recorder.validation_error.connect(errors.append)

        recorder.start_recording()
        self.assertTrue(recorder.is_recording)

        # Bare key rejected
        bare_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
        recorder.keyPressEvent(bare_ev)
        self.assertEqual(len(errors), 1)
        self.assertTrue(recorder.is_recording)

        # Auto-repeat ignored
        repeat_ev = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_K,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
            "",
            True,
        )
        recorder.keyPressEvent(repeat_ev)
        self.assertEqual(recorded, [])

        # Valid combo recorded
        valid_ev = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_K,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        recorder.keyPressEvent(valid_ev)
        self.assertEqual(recorded, ["Ctrl + Shift + K"])
        self.assertFalse(recorder.is_recording)
        recorder.deleteLater()

        # SettingsWindow apply and restore default
        active = {"value": "Ctrl + Alt + Space"}

        def fake_rebind(s):
            active["value"] = s
            return True, ""

        win = SettingsWindow(
            get_shortcut_fn=lambda: active["value"],
            rebind_shortcut_fn=fake_rebind,
        )
        win.recorder.set_shortcut("Ctrl + Shift + K")
        win.apply_recorded_shortcut()
        self.assertEqual(active["value"], "Ctrl + Shift + K")
        self.assertIn("Ctrl + Shift + K", win.current_label.text())

        win.restore_default()
        self.assertEqual(active["value"], DEFAULT_SHORTCUT_STRING)
        win.close()
        win.deleteLater()
        app.processEvents()

    def test_settings_window_conflict_error_feedback(self):
        win = SettingsWindow(
            get_shortcut_fn=lambda: "Ctrl + Alt + Space",
            rebind_shortcut_fn=lambda _s: (False, "Shortcut is already in use"),
        )
        win.recorder.set_shortcut("Ctrl + Shift + K")
        win.apply_recorded_shortcut()
        self.assertTrue(win.feedback_label.isVisibleTo(win))
        self.assertEqual(win.feedback_label.text(), "Shortcut is already in use")
        self.assertIn("Ctrl + Alt + Space", win.current_label.text())
        self.assertNotIn("updated", win.feedback_label.text().lower())
        win.close()
        win.deleteLater()
        app.processEvents()


class TestRemediationCoverage(unittest.TestCase):
    def test_background_thread_raises_runtime_error(self):
        import threading

        mgr = HotkeyManager(qapp=app, user32_dll=FakeUser32())
        errors = []

        def worker_start():
            try:
                mgr.start("Ctrl + Alt + Space")
            except RuntimeError as exc:
                errors.append(("start", str(exc)))

        def worker_rebind():
            try:
                mgr.rebind("Ctrl + Shift + K")
            except RuntimeError as exc:
                errors.append(("rebind", str(exc)))

        for fn in (worker_start, worker_rebind):
            t = threading.Thread(target=fn)
            t.start()
            t.join(timeout=5)

        self.assertEqual(len(errors), 2)
        self.assertIn("Qt GUI main thread", errors[0][1])
        self.assertIn("Qt GUI main thread", errors[1][1])

    def test_escape_dismiss_listener_direct_lifecycle(self):
        from pynput import keyboard

        dismissed = []
        created_listeners = []

        class _FakeListener:
            def __init__(self, on_release=None):
                self.on_release = on_release
                self.alive = False
                self.start_calls = 0
                self.stop_calls = 0
                created_listeners.append(self)

            def start(self):
                self.alive = True
                self.start_calls += 1

            def stop(self):
                self.alive = False
                self.stop_calls += 1

            def is_alive(self):
                return self.alive

        with patch("pynput.keyboard.Listener", _FakeListener):
            esc = EscapeDismissListener(on_dismiss=lambda: dismissed.append(True))
            self.assertFalse(esc.is_active())

            esc.start()
            self.assertTrue(esc.is_active())
            self.assertEqual(len(created_listeners), 1)

            # Repeated start() must not spawn a duplicate listener
            esc.start()
            self.assertEqual(len(created_listeners), 1)
            self.assertEqual(created_listeners[0].start_calls, 1)

            # Non-Esc key ignored; Esc key invokes callback
            created_listeners[0].on_release(keyboard.Key.space)
            self.assertEqual(dismissed, [])
            created_listeners[0].on_release(keyboard.Key.esc)
            self.assertEqual(dismissed, [True])

            # Stop and repeated stop()
            esc.stop()
            self.assertFalse(esc.is_active())
            self.assertEqual(created_listeners[0].stop_calls, 1)
            esc.stop()
            self.assertEqual(created_listeners[0].stop_calls, 1)

    def test_clipboard_capture_releases_windows_modifiers(self):
        from pynput import keyboard
        from desktop.utils.clipboard import capture_selected_text

        released = []

        class _MockController:
            def press(self, key):
                pass

            def tap(self, key):
                pass

            def release(self, key):
                released.append(key)

        with patch("desktop.utils.clipboard.get_clipboard_text", side_effect=["orig", "copied"]), \
             patch("desktop.utils.clipboard.set_clipboard_text"):
            result = capture_selected_text(controller=_MockController(), timeout=0.05)

        self.assertEqual(result, "copied")
        self.assertIn(keyboard.Key.cmd, released)
        self.assertIn(keyboard.Key.cmd_l, released)
        self.assertIn(keyboard.Key.cmd_r, released)

    def test_startup_notice_uses_configured_shortcut_hint(self):
        mock_orch = MagicMock(spec=AppOrchestrator)
        mock_orch.get_active_shortcut.return_value = "Ctrl + Shift + K"
        window = AssistantBubbleWindow()
        app_mgr = KyaRayApplication(qapp=app, orchestrator=mock_orch, window=window)

        app_mgr._on_ui_startup_notice("offline", "Backend starting")
        html = window.response_browser.toHtml()
        self.assertIn("Ctrl + Shift + K", html)
        self.assertNotIn("Ctrl + Alt + Space", html)

        app_mgr.shutdown()
        window.deleteLater()
        app.processEvents()

    def test_start_banner_and_no_selection_use_configured_shortcut(self):
        import io
        from contextlib import redirect_stdout

        for shortcut in ("Ctrl + Shift + K", DEFAULT_SHORTCUT_STRING):
            with self.subTest(shortcut=shortcut):
                mock_orch = MagicMock(spec=AppOrchestrator)
                mock_orch.get_active_shortcut.return_value = shortcut
                window = AssistantBubbleWindow()
                app_mgr = KyaRayApplication(qapp=app, orchestrator=mock_orch, window=window)

                buf = io.StringIO()
                with patch.object(app_mgr, "check_first_launch_setup", return_value=False), \
                     patch("desktop.app.QTimer.singleShot"), \
                     redirect_stdout(buf):
                    app_mgr.start(check_prereqs=False)

                banner = buf.getvalue()
                self.assertIn(f"Select text in any window and press {shortcut}.", banner)
                if shortcut != DEFAULT_SHORTCUT_STRING:
                    self.assertNotIn(DEFAULT_SHORTCUT_STRING, banner)

                app_mgr._on_ui_no_selection(run_id=1)
                html = window.response_browser.toHtml()
                self.assertIn(shortcut, html)
                if shortcut != DEFAULT_SHORTCUT_STRING:
                    self.assertNotIn(DEFAULT_SHORTCUT_STRING, html)

                app_mgr.shutdown()
                window.deleteLater()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()
