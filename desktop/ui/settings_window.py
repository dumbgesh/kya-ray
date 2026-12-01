"""
desktop/ui/settings_window.py - Minimal Shortcut Settings Window matching Kya-Ray's light theme.

Allows users to:
- View the active global shortcut
- Record a new shortcut using KeySequenceRecorder
- Apply the shortcut with live conflict/validation feedback
- Restore the default shortcut (Ctrl + Alt + Space)
"""

from typing import Callable, Optional, Tuple

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from desktop.core.shortcut import DEFAULT_SHORTCUT_STRING
from desktop.ui.components import KeySequenceRecorder
from desktop.ui.styles import LIGHT_THEME_QSS, PALETTE


class SettingsWindow(QWidget):
    """Minimal floating Settings window for customizing the global activation shortcut."""

    shortcut_changed = Signal(str)
    dismissed = Signal()

    def __init__(
        self,
        get_shortcut_fn: Callable[[], str],
        rebind_shortcut_fn: Callable[[str], Tuple[bool, str]],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._get_shortcut_fn = get_shortcut_fn
        self._rebind_shortcut_fn = rebind_shortcut_fn
        self._drag_pos = QPoint()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(LIGHT_THEME_QSS)

        self._setup_ui()
        self.resize(460, 300)
        self.setMinimumSize(420, 280)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._handle_escape_shortcut)

        self._close_shortcut = QShortcut(QKeySequence("Ctrl+W"), self)
        self._close_shortcut.activated.connect(self.dismiss)

        self.refresh_current_shortcut()

    def _setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(10, 10, 10, 10)
        outer_layout.setSpacing(0)

        self.container = QFrame(self)
        self.container.setObjectName("containerFrame")

        shadow = QGraphicsDropShadowEffect(self.container)
        shadow.setBlurRadius(24)
        shadow.setColor(QColor(0, 0, 0, 45))
        shadow.setOffset(0, 6)
        self.container.setGraphicsEffect(shadow)

        outer_container_layout = QVBoxLayout(self.container)
        outer_container_layout.setContentsMargins(12, 12, 12, 12)
        outer_container_layout.setSpacing(0)

        self.inner_card = QFrame(self.container)
        self.inner_card.setObjectName("innerCard")

        card_layout = QVBoxLayout(self.inner_card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # Header
        self.header_frame = QFrame(self.inner_card)
        self.header_frame.setObjectName("headerBar")
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(20, 14, 16, 10)
        header_layout.setSpacing(8)

        self.title_label = QLabel("Shortcut Settings", self.header_frame)
        self.title_label.setObjectName("titleLabel")
        header_layout.addWidget(self.title_label)
        header_layout.addStretch(1)

        self.close_btn = QPushButton("×", self.header_frame)
        self.close_btn.setObjectName("closeButton")
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self.dismiss)
        header_layout.addWidget(self.close_btn)
        card_layout.addWidget(self.header_frame)

        divider = QFrame(self.inner_card)
        divider.setObjectName("divider")
        card_layout.addWidget(divider)

        # Body
        body_widget = QWidget(self.inner_card)
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(20, 16, 20, 18)
        body_layout.setSpacing(12)

        desc_label = QLabel(
            "Click the box below and press a modifier + key combination (e.g., Ctrl + Shift + K).",
            body_widget,
        )
        desc_label.setWordWrap(True)
        desc_label.setStyleSheet(f"font-size: 12.5px; color: {PALETTE['text_secondary']};")
        body_layout.addWidget(desc_label)

        self.current_label = QLabel("", body_widget)
        self.current_label.setStyleSheet(f"font-size: 12px; color: {PALETTE['text_muted']};")
        body_layout.addWidget(self.current_label)

        self.recorder = KeySequenceRecorder(
            initial_shortcut=DEFAULT_SHORTCUT_STRING,
            parent=body_widget,
        )
        self.recorder.shortcut_recorded.connect(self._on_shortcut_recorded)
        self.recorder.validation_error.connect(self._on_validation_error)
        body_layout.addWidget(self.recorder)

        self.feedback_label = QLabel("", body_widget)
        self.feedback_label.setWordWrap(True)
        self.feedback_label.setVisible(False)
        body_layout.addWidget(self.feedback_label)

        body_layout.addStretch(1)

        # Action row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.restore_btn = QPushButton("Restore Default", body_widget)
        self.restore_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_btn.setStyleSheet(
            f"QPushButton {{ background-color: {PALETTE['btn_bg']}; color: {PALETTE['text_primary']}; "
            f"border: 1px solid {PALETTE['btn_border']}; border-radius: 8px; padding: 8px 14px; "
            "font-size: 12.5px; font-weight: 600; }"
            f"QPushButton:hover {{ background-color: {PALETTE['btn_hover']}; }}"
        )
        self.restore_btn.clicked.connect(self.restore_default)
        btn_row.addWidget(self.restore_btn)

        btn_row.addStretch(1)

        self.apply_btn = QPushButton("Apply Shortcut", body_widget)
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setStyleSheet(
            f"QPushButton {{ background-color: {PALETTE['primary']}; color: #FFFFFF; "
            "border: none; border-radius: 8px; padding: 8px 16px; font-size: 12.5px; font-weight: 600; }"
            f"QPushButton:hover {{ background-color: {PALETTE['primary_hover']}; }}"
            f"QPushButton:pressed {{ background-color: {PALETTE['primary_active']}; }}"
        )
        self.apply_btn.clicked.connect(self.apply_recorded_shortcut)
        btn_row.addWidget(self.apply_btn)

        body_layout.addLayout(btn_row)
        card_layout.addWidget(body_widget, 1)

        outer_container_layout.addWidget(self.inner_card)
        outer_layout.addWidget(self.container)

    def _set_feedback(self, message: str, is_error: bool = False):
        if not message:
            self.feedback_label.setVisible(False)
            self.feedback_label.setText("")
            return
        color = PALETTE["error"] if is_error else PALETTE["success"]
        bg = PALETTE["error_bg"] if is_error else PALETTE["success_bg"]
        self.feedback_label.setStyleSheet(
            f"font-size: 12px; color: {color}; background-color: {bg}; "
            "border-radius: 6px; padding: 6px 10px;"
        )
        self.feedback_label.setText(message)
        self.feedback_label.setVisible(True)

    def refresh_current_shortcut(self):
        """Reloads the active shortcut from the orchestrator/preferences."""
        active = self._get_shortcut_fn() or DEFAULT_SHORTCUT_STRING
        self.current_label.setText(f"Active shortcut: {active}")
        self.recorder.set_shortcut(active)
        self._set_feedback("")

    def _on_shortcut_recorded(self, shortcut: str):
        self._set_feedback(f"Recorded '{shortcut}'. Click Apply Shortcut to save.", is_error=False)

    def _on_validation_error(self, error_msg: str):
        self._set_feedback(error_msg, is_error=True)

    def apply_recorded_shortcut(self):
        """Attempts to register and persist the currently displayed shortcut."""
        candidate = self.recorder.current_shortcut
        ok, err_msg = self._rebind_shortcut_fn(candidate)
        if ok:
            active = self._get_shortcut_fn() or candidate
            self.current_label.setText(f"Active shortcut: {active}")
            self.recorder.set_shortcut(active)
            self._set_feedback(f"Shortcut updated to '{active}'.", is_error=False)
            self.shortcut_changed.emit(active)
        else:
            self._set_feedback(err_msg or "Failed to update shortcut.", is_error=True)

    def restore_default(self):
        """Restores and applies the default Ctrl + Alt + Space shortcut."""
        self.recorder.set_shortcut(DEFAULT_SHORTCUT_STRING)
        self.apply_recorded_shortcut()

    def _handle_escape_shortcut(self):
        if self.recorder.is_recording:
            self.recorder.cancel_recording()
        else:
            self.dismiss()

    def dismiss(self):
        self.recorder.cancel_recording()
        self.hide()
        self.dismissed.emit()

    # Window dragging
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and not self._drag_pos.isNull():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = QPoint()
        event.accept()
