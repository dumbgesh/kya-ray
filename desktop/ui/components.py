"""
desktop/ui/components.py - Reusable PySide6 UI components for Kya-Ray.

Matched to reference design:
- IntentBadge: Royal blue uppercase pill badge (EXPLAIN, SUMMARY, CODE, CREATE) on soft blue background.
- CopyButton: Clean 32x32px rounded square icon button with copy icon / checkmark state.
- ResizeGripHandle: Clean 32x32px rounded square size grip with 3x3 dot matrix.
- LoadingIndicator: Clean subtle thinking indicator.
- SourceTextCard: Preserved for API and backward compatibility.
"""

from typing import Optional, Callable
from PySide6.QtCore import Qt, Signal, QTimer, QRectF, QPointF, QSize
from PySide6.QtGui import QPainter, QPainterPath, QPen, QBrush, QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
    QApplication,
)

from desktop.utils.clipboard import set_clipboard_text
from desktop.utils.config import INTENT_DISPLAY_LABELS


class IntentBadge(QLabel):
    """A pill-shaped badge displaying the detected intent in uppercase royal blue."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("", parent)
        self.setObjectName("intentBadge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(26)
        self._intent_raw = ""
        self.setVisible(False)

    def set_intent(self, intent_key: str):
        label = INTENT_DISPLAY_LABELS.get(intent_key, "")
        self._intent_raw = label
        if label:
            super().setText(label)  # Keeps "Explain", "Code", etc. for test assertions
            self.setVisible(True)
            self.updateGeometry()
            self.update()
        else:
            super().setText("")
            self.setVisible(False)

    def sizeHint(self) -> QSize:
        text = (self._intent_raw or self.text()).upper()
        if not text:
            return super().sizeHint()
        font = self.font()
        font.setPixelSize(11)
        font.setBold(True)
        fm = QFontMetrics(font)
        text_width = fm.horizontalAdvance(text)
        return QSize(text_width + 26, 26)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        # Draw pill background
        painter.setPen(QPen(QColor("#D6E4FF"), 1))
        painter.setBrush(QBrush(QColor("#EDF3FF")))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 12, 12)

        # Draw uppercase text matching reference
        display_text = (self._intent_raw or self.text()).upper()
        if display_text:
            painter.setPen(QColor("#0B4CC2"))
            font = self.font()
            font.setPixelSize(11)
            font.setBold(True)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, display_text)


class SourceTextCard(QFrame):
    """Displays a preview of the selected text captured from the user's screen."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("sourceCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)

        self._prefix_label = QLabel("SELECTED", self)
        self._prefix_label.setObjectName("sourcePrefix")

        self._text_label = QLabel("", self)
        self._text_label.setObjectName("sourceSnippet")
        self._text_label.setWordWrap(True)

        layout.addWidget(self._prefix_label)
        layout.addWidget(self._text_label)

    def set_text(self, text: str):
        cleaned = text.strip() if text else ""
        if len(cleaned) > 160:
            preview = cleaned[:157] + "..."
        else:
            preview = cleaned

        self._text_label.setText(preview)
        self.setVisible(bool(cleaned))


class CopyButton(QPushButton):
    """Copy button rendered as a clean 32x32 icon button matching the reference."""

    def __init__(self, get_text_callback: Optional[Callable[[], str]] = None, parent: Optional[QWidget] = None):
        super().__init__("Copy", parent)
        self.setObjectName("actionButton")
        self.setToolTip("Copy response")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("copied", "false")
        self.setFixedSize(36, 36)
        self.get_text_callback = get_text_callback
        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self._reset_state)
        self.clicked.connect(self._handle_copy)

    def _handle_copy(self):
        text_to_copy = self.get_text_callback() if self.get_text_callback else ""
        if text_to_copy:
            set_clipboard_text(text_to_copy)
            app = QApplication.instance()
            if app:
                app.processEvents()

            self.setText("✓ Copied!")
            self.setProperty("copied", "true")
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
            self._reset_timer.start(1500)

    def _reset_state(self):
        self.setText("Copy")
        self.setProperty("copied", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        is_copied = (self.property("copied") == "true")
        is_hovered = self.underMouse()
        is_pressed = self.isDown()

        # Background and border styling
        if is_copied:
            bg_color = QColor("#E6F4EA")
            border_color = QColor("#A7F3D0")
        elif is_pressed:
            bg_color = QColor("#D1D5DB")
            border_color = QColor("#9CA3AF")
        elif is_hovered:
            bg_color = QColor("#E8EFFB")
            border_color = QColor("#D1DDF5")
        else:
            bg_color = QColor("#F3F6FC")
            border_color = QColor("#E1E8F5")

        rect = self.rect()
        painter.setPen(QPen(border_color, 1))
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)

        if is_copied:
            # Draw green checkmark
            painter.setPen(QPen(QColor("#10B981"), 2))
            cx = rect.center().x()
            cy = rect.center().y()
            p1 = QPointF(cx - 5, cy)
            p2 = QPointF(cx - 1, cy + 4)
            p3 = QPointF(cx + 5, cy - 4)
            painter.drawLine(p1, p2)
            painter.drawLine(p2, p3)
        else:
            # Draw copy icon (overlapping rounded rectangles) centered in 36x36
            icon_color = QColor("#4B5563")
            painter.setPen(QPen(icon_color, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)

            # Rear rectangle
            painter.drawRoundedRect(QRectF(15, 11, 10, 10), 2, 2)
            # Front rectangle
            painter.setBrush(QBrush(bg_color))
            painter.drawRoundedRect(QRectF(11, 15, 10, 10), 2, 2)


class ResizeGripHandle(QSizeGrip):
    """Unobtrusive corner resize grip preserving window resizing without visual clutter."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("gripHandle")
        self.setToolTip("Resize")
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)

    def paintEvent(self, event):
        # Intentionally transparent to preserve the clean reference bottom-right corner
        return


class YellowAccentDivider(QWidget):
    """Horizontal divider with the signature yellow angled corner accent on the left."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("yellowAccentDivider")
        self.setFixedHeight(18)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        line_y = 3.0

        # Thin horizontal divider line
        painter.setPen(QPen(QColor("#E5EAF3"), 1.0))
        painter.drawLine(QPointF(0.0, line_y), QPointF(float(w), line_y))

        # Yellow angled corner accent on the left
        path = QPainterPath()
        path.moveTo(28.0, line_y)
        path.lineTo(10.0, line_y)
        path.quadTo(7.0, line_y, 5.8, line_y + 3.0)
        path.lineTo(1.5, 15.0)

        pen = QPen(
            QColor("#FFC107"),
            3.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class LoadingIndicator(QLabel):
    """Subtle thinking state indicator."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("", parent)
        self.setObjectName("loadingIndicator")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setInterval(320)
        self._timer.timeout.connect(self._update_dots)
        self.setVisible(False)
        self.setStyleSheet(
            "font-size: 13px; font-weight: 500; color: #6B7280; padding: 12px 0px;"
        )

    def start(self):
        self._step = 0
        self.setText("Thinking...")
        self.setVisible(True)
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self.setVisible(False)

    def _update_dots(self):
        dots = ["Thinking.", "Thinking..", "Thinking..."]
        self.setText(dots[self._step % len(dots)])
        self._step += 1


class KeySequenceRecorder(QPushButton):
    """
    Reusable button-style shortcut recorder widget.
    Click to begin recording, then press a modifier + primary key combination.
    Ignores key auto-repeat, cancels on Esc, and emits shortcut_recorded or validation_error.
    """

    shortcut_recorded = Signal(str)
    validation_error = Signal(str)

    def __init__(self, initial_shortcut: str = "Ctrl + Alt + Space", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("keySequenceRecorder")
        self.setCheckable(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(38)

        self._current_shortcut = initial_shortcut
        self._recording = False
        self._update_display()
        self.clicked.connect(self.start_recording)

    @property
    def current_shortcut(self) -> str:
        return self._current_shortcut

    @property
    def is_recording(self) -> bool:
        return self._recording

    def set_shortcut(self, shortcut: str):
        """Sets the displayed normalized shortcut and exits recording mode."""
        self._current_shortcut = shortcut
        self._recording = False
        self._update_display()

    def start_recording(self):
        """Enters interactive key-recording state."""
        self._recording = True
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._update_display()

    def cancel_recording(self):
        """Cancels recording and restores the previously displayed shortcut."""
        self._recording = False
        self._update_display()

    def _update_display(self):
        if self._recording:
            self.setText("Press shortcut keys... (Esc to cancel)")
            self.setStyleSheet(
                "QPushButton#keySequenceRecorder {"
                "  background-color: #EBF2FF;"
                "  border: 1.5px solid #2563EB;"
                "  border-radius: 8px;"
                "  color: #2563EB;"
                "  font-size: 13px;"
                "  font-weight: 600;"
                "  padding: 8px 12px;"
                "  text-align: left;"
                "}"
            )
        else:
            self.setText(self._current_shortcut)
            self.setStyleSheet(
                "QPushButton#keySequenceRecorder {"
                "  background-color: #F8F9FA;"
                "  border: 1px solid #E2E4E9;"
                "  border-radius: 8px;"
                "  color: #1F242F;"
                "  font-size: 13px;"
                "  font-weight: 600;"
                "  padding: 8px 12px;"
                "  text-align: left;"
                "}"
                "QPushButton#keySequenceRecorder:hover {"
                "  border-color: #2563EB;"
                "  background-color: #FFFFFF;"
                "}"
            )

    def keyPressEvent(self, event):
        if not self._recording:
            super().keyPressEvent(event)
            return

        if event.isAutoRepeat():
            event.accept()
            return

        qt_key = event.key()
        if qt_key == int(Qt.Key.Key_Escape):
            self.cancel_recording()
            event.accept()
            return

        # Ignore standalone modifier presses until a primary key is pressed
        pure_modifiers = {
            int(Qt.Key.Key_Control),
            int(Qt.Key.Key_Shift),
            int(Qt.Key.Key_Alt),
            int(Qt.Key.Key_AltGr),
            int(Qt.Key.Key_Meta),
        }
        if qt_key in pure_modifiers:
            event.accept()
            return

        from desktop.core.shortcut import ShortcutValidationError, shortcut_from_qt_key

        try:
            spec = shortcut_from_qt_key(
                qt_key=qt_key,
                qt_modifiers_int=int(event.modifiers().value),
                native_vk=int(event.nativeVirtualKey() or 0),
            )
            self._current_shortcut = spec.display_name
            self._recording = False
            self._update_display()
            self.shortcut_recorded.emit(spec.display_name)
        except ShortcutValidationError as exc:
            self.validation_error.emit(str(exc))

        event.accept()

    def keyReleaseEvent(self, event):
        if self._recording:
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        if self._recording:
            self.cancel_recording()
        super().focusOutEvent(event)
