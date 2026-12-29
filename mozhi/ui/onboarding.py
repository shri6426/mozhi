"""First run: pick a microphone, pick a model, learn the shortcut."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from ..audio.devices import default_input_device, input_devices
from ..speech.models import PARAKEET_ID, get_model_entry, is_downloaded
from .hub.widgets import BrandMark, make_keycaps
from .theme import (
    APP_ICON_PATH, DEFAULT_ACCENT_ID, DEFAULT_THEME_ID, build_stylesheet, resolve_theme, ui_font,
)


# The three choices that cover almost everyone. The full list is in Models.
_MODEL_CHOICES = (
    ("base.en", "Quick start", "English. Small download, good accuracy, light on older PCs."),
    (PARAKEET_ID, "Most accurate English", "Far fewer mistakes. Needs about 1 GB of free memory."),
    ("small", "Tamil, Hindi and more", "Around 100 languages, including mixing with English."),
)


class ModelChoice(QPushButton):
    """A whole-row radio button: name, what it is good for, and its size."""

    def __init__(self, model_id: str, title: str, detail: str, active) -> None:
        super().__init__()
        self.model_id = model_id
        self._title, self._detail, self._theme = title, detail, active
        entry = get_model_entry(model_id)
        self._size = "Downloaded" if is_downloaded(model_id) else f"{entry.size_mb if entry else 0} MB"
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(68)
        self.setAccessibleName(f"{title}. {detail} {self._size}")

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._theme.palette
        accent = QColor(self._theme.accent.hex)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor(t.surface_alt if on or self.underMouse() else t.surface))
        p.setPen(QPen(accent if on else QColor(t.ink if self.hasFocus() else t.border), 1.6 if on else 1))
        p.drawRoundedRect(r, 6, 6)
        c = QPointF(24, r.center().y())
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(accent if on else QColor(t.border_strong), 1.8))
        p.drawEllipse(c, 8, 8)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(c, 4, 4)
        text = r.adjusted(46, 12, -16, -12)
        p.setFont(ui_font(15, QFont.DemiBold))
        p.setPen(QColor(t.ink))
        p.drawText(text, Qt.AlignLeft | Qt.AlignTop, self._title)
        p.setFont(ui_font(13))
        p.setPen(QColor(t.muted))
        p.drawText(text, Qt.AlignLeft | Qt.AlignBottom, self._detail)
        p.drawText(text, Qt.AlignRight | Qt.AlignTop, self._size)
        p.end()


class OnboardingWizard(QDialog):
    def __init__(
        self,
        parent=None,
        on_complete=None,
        theme_id: str | None = None,
        accent_id: str | None = None,
        devices: list[dict] | None = None,
        default_device_index: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.on_complete = on_complete
        # Injectable so documentation screenshots and tests never enumerate
        # (and accidentally publish) the user's real hardware names.
        self._devices = devices
        self._default_device_index = default_device_index
        self.setWindowTitle("Welcome to MOZHI")
        self.setWindowIcon(QIcon(APP_ICON_PATH))
        self.setModal(True)
        self.setFixedSize(600, 500)

        theme_id = theme_id or getattr(parent, "_theme_id", DEFAULT_THEME_ID)
        accent_id = accent_id or getattr(parent, "_accent_id", DEFAULT_ACCENT_ID)
        self._active_theme = resolve_theme(theme_id, accent_id)
        self.setStyleSheet(build_stylesheet(theme_id, accent_id))

        self._selected_mic: int | None = None
        self._selected_model = "base.en"
        for model_id, _title, _detail in _MODEL_CHOICES:
            if is_downloaded(model_id):
                self._selected_model = model_id
                break

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 34, 36, 28)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        for build in (self._page_welcome, self._page_model, self._page_finish):
            self._stack.addWidget(build())
        root.addWidget(self._stack, 1)

        nav = QHBoxLayout()
        self._step_label = QLabel("")
        self._step_label.setObjectName("Muted")
        nav.addWidget(self._step_label)
        nav.addStretch()
        self._btn_back = QPushButton("Back")
        self._btn_back.setObjectName("Ghost")
        self._btn_back.clicked.connect(lambda: self._show_page(self._stack.currentIndex() - 1))
        nav.addWidget(self._btn_back)
        self._btn_next = QPushButton("")
        self._btn_next.setObjectName("Primary")
        self._btn_next.setDefault(True)
        self._btn_next.clicked.connect(self._next)
        nav.addWidget(self._btn_next)
        root.addLayout(nav)
        self._show_page(0)

    # ------------------------------------------------------------ navigation
    def _show_page(self, idx: int) -> None:
        last = self._stack.count() - 1
        idx = max(0, min(idx, last))
        self._stack.setCurrentIndex(idx)
        self._btn_back.setVisible(idx > 0)
        self._btn_next.setText(("Choose a model", "Continue", "Start dictating")[idx])
        self._step_label.setText(f"Step {idx + 1} of {last + 1}")

    def _next(self) -> None:
        if self._stack.currentIndex() < self._stack.count() - 1:
            self._show_page(self._stack.currentIndex() + 1)
            return
        if self.on_complete:
            self.on_complete()
        self.accept()

    # ------------------------------------------------------------ pages
    @staticmethod
    def _page(title: str, body: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        head = QLabel(title)
        head.setObjectName("Hero")
        head.setWordWrap(True)
        lay.addWidget(head)
        text = QLabel(body)
        text.setObjectName("PageSubtitle")
        text.setWordWrap(True)
        lay.addWidget(text)
        lay.addSpacing(14)
        return page, lay

    def _page_welcome(self) -> QWidget:
        page, lay = self._page(
            "Talk instead of typing",
            "Hold a shortcut in any app, say what you want to write, and let go. "
            "Everything happens on this PC, so nothing you say is sent anywhere.",
        )
        mark = BrandMark(44)
        mark.set_accent(self._active_theme.accent.hex)
        lay.insertWidget(0, mark)
        lay.insertSpacing(1, 10)
        label = QLabel("Which microphone should MOZHI use?")
        label.setObjectName("RowTitle")
        lay.addWidget(label)
        self._mic_combo = QComboBox()
        self._mic_combo.addItem("Windows default", None)
        devs = list(self._devices) if self._devices is not None else input_devices()
        for d in devs:
            self._mic_combo.addItem(d["name"], d["index"])
        default_idx = (
            self._default_device_index if self._devices is not None else default_input_device()
        )
        i = self._mic_combo.findData(default_idx) if default_idx is not None else -1
        self._mic_combo.setCurrentIndex(max(0, i))
        self._selected_mic = self._mic_combo.currentData()
        self._mic_combo.currentIndexChanged.connect(
            lambda _i: setattr(self, "_selected_mic", self._mic_combo.currentData())
        )
        label.setBuddy(self._mic_combo)
        lay.addWidget(self._mic_combo)
        lay.addStretch()
        return page

    def _page_model(self) -> QWidget:
        page, lay = self._page(
            "What will you speak?",
            "MOZHI downloads this once and then works offline. You can switch any time in Models.",
        )
        group = QButtonGroup(self)
        group.setExclusive(True)
        for model_id, title, detail in _MODEL_CHOICES:
            row = ModelChoice(model_id, title, detail, self._active_theme)
            row.setChecked(model_id == self._selected_model)
            row.clicked.connect(lambda _c=False, m=model_id: setattr(self, "_selected_model", m))
            group.addButton(row)
            lay.addWidget(row)
        lay.addStretch()
        return page

    def _page_finish(self) -> QWidget:
        page, lay = self._page(
            "Three things to remember",
            "The model downloads in the background. You can dictate as soon as it finishes.",
        )
        for keys, text in (
            (("Win", "Shift"), "Hold while you talk, let go to insert"),
            (("Win", "Shift", "Space"), "Press once to keep listening, again to stop"),
            (("Esc",), "Throw away what you just said"),
        ):
            line = QFrame()
            line.setObjectName("Divider")
            lay.addWidget(line)
            row = QHBoxLayout()
            row.setContentsMargins(0, 6, 0, 6)
            row.addWidget(QLabel(text), 1)
            row.addWidget(make_keycaps(keys))
            lay.addLayout(row)
        lay.addStretch()
        return page

    def selected_mic_index(self) -> int | None:
        return self._selected_mic

    def selected_model_id(self) -> str:
        return self._selected_model or "base.en"

    def selected_style_id(self) -> str:
        """Styles are one click away on the Dictate page, so setup doesn't ask."""
        return "natural"


__all__ = ["OnboardingWizard"]
