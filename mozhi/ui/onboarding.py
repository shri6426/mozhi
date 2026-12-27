"""First-run onboarding wizard: mic, speech model, writing style, finish."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QFrame, QProgressBar, QButtonGroup,
)

from ..audio.devices import input_devices, default_input_device
from ..editing.style import STYLES
from ..speech.models import list_models, is_downloaded
from .hub.main_window import BrandMark
from .theme import (
    APP_ICON_PATH, build_stylesheet, resolve_theme,
    DEFAULT_THEME_ID, DEFAULT_ACCENT_ID, FONT_FAMILY,
)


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
        self.resize(580, 480)

        self._theme_id = theme_id or getattr(parent, "_theme_id", DEFAULT_THEME_ID)
        self._accent_id = accent_id or getattr(parent, "_accent_id", DEFAULT_ACCENT_ID)
        self._active_theme = resolve_theme(self._theme_id, self._accent_id)
        self.setStyleSheet(
            build_stylesheet(self._active_theme.palette.id, self._active_theme.accent.id)
        )

        self._step = 0
        self._selected_mic: int | None = None
        self._selected_model: str = "base.en"
        self._selected_style: str = "natural"
        self._model_chosen = False
        self._pages = [
            self._page_mic,
            self._page_model,
            self._page_style,
            self._page_finish,
        ]
        self._build_ui()
        self._show_page(0)

    def _build_ui(self) -> None:
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(28, 24, 28, 24)
        self._root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(9)
        brand = BrandMark(28)
        brand.set_accent(self._active_theme.accent.hex)
        header.addWidget(brand)
        wordmark = QLabel("MOZHI")
        wordmark_font = QFont(FONT_FAMILY)
        wordmark_font.setPixelSize(14)
        wordmark_font.setWeight(QFont.ExtraBold)
        wordmark_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.8)
        wordmark.setFont(wordmark_font)
        header.addWidget(wordmark)
        header.addStretch()
        self._step_dots = QLabel("")
        self._step_dots.setObjectName("MonoMeta")
        self._step_dots.setStyleSheet(
            f"color: {self._active_theme.accent.hex}; font-size: 12px;"
        )
        header.addWidget(self._step_dots)
        self._step_badge = QLabel("")
        self._step_badge.setObjectName("Pill")
        header.addWidget(self._step_badge)
        self._root.addLayout(header)

        self._title = QLabel("Set up MOZHI")
        self._title.setObjectName("DisplayTitle")
        self._root.addWidget(self._title)

        self._subtitle = QLabel("")
        self._subtitle.setObjectName("PageSubtitle")
        self._subtitle.setWordWrap(True)
        self._root.addWidget(self._subtitle)

        self._page_stack = QVBoxLayout()
        self._page_stack.setSpacing(0)
        self._root.addLayout(self._page_stack, 1)

        self._nav = QHBoxLayout()
        self._btn_back = QPushButton("Back")
        self._btn_back.clicked.connect(self._prev)
        self._btn_back.setEnabled(False)
        self._btn_next = QPushButton("Next")
        self._btn_next.setObjectName("Primary")
        self._btn_next.clicked.connect(self._next)
        self._nav.addWidget(self._btn_back)
        self._nav.addStretch()
        self._nav.addWidget(self._btn_next)
        self._root.addLayout(self._nav)

    def _clear_page(self) -> None:
        while self._page_stack.count():
            item = self._page_stack.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _show_page(self, idx: int) -> None:
        self._step = idx
        self._clear_page()
        self._pages[idx]()
        self._btn_back.setEnabled(idx > 0)
        last = idx == len(self._pages) - 1
        self._btn_next.setText("Start using MOZHI" if last else "Next")
        self._step_badge.setText(f"STEP {idx + 1} / {len(self._pages)}")
        self._step_dots.setText(
            "  ".join("●" if i == idx else "○" for i in range(len(self._pages)))
        )

    def _prev(self) -> None:
        if self._step > 0:
            self._capture_selection()
            self._show_page(self._step - 1)

    def _capture_selection(self) -> None:
        if self._step == 0 and hasattr(self, "_mic_combo"):
            try:
                self._selected_mic = self._mic_combo.currentData()
            except RuntimeError:
                pass
        elif self._step == 1 and hasattr(self, "_model_combo"):
            try:
                self._selected_model = self._model_combo.currentData() or "base.en"
                self._model_chosen = True
            except RuntimeError:
                pass

    def _next(self) -> None:
        self._capture_selection()
        if self._step < len(self._pages) - 1:
            self._show_page(self._step + 1)
        else:
            self._finish()

    def _finish(self) -> None:
        if self.on_complete:
            self.on_complete()
        self.accept()

    def _make_card(self) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("Panel")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(11)
        return frame, lay

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-size: 12px; font-weight: 600;")
        return label

    def _page_mic(self) -> None:
        self._title.setText("Microphone")
        self._subtitle.setText("MOZHI opens the mic only while you hold your shortcut.")
        frame, lay = self._make_card()
        lay.addWidget(self._field_label("Input device"))
        self._mic_combo = QComboBox()
        self._mic_combo.addItem("System default microphone", None)
        devs = list(self._devices) if self._devices is not None else input_devices()
        default_idx = (
            self._default_device_index if self._devices is not None else default_input_device()
        )
        for d in devs:
            # The OS default device is preselected below; appending "(default)"
            # to long device names only caused the combo text to be clipped.
            self._mic_combo.addItem(d["name"], d["index"])
        i = -1
        if self._selected_mic is not None:
            i = self._mic_combo.findData(self._selected_mic)
        if i < 0 and default_idx is not None:
            i = self._mic_combo.findData(default_idx)
        if i >= 0:
            self._mic_combo.setCurrentIndex(i)
        lay.addWidget(self._mic_combo)
        hint = QLabel("You can calibrate levels anytime in Settings → Microphone.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def _page_model(self) -> None:
        self._title.setText("Speech model")
        self._subtitle.setText("Downloads once and runs fully offline on your PC.")
        frame, lay = self._make_card()
        lay.addWidget(self._field_label("Model"))
        self._model_combo = QComboBox()
        models = list_models()
        self._models_by_id = {m.id: m for m in models}
        for m in models:
            installed = "  ✓" if is_downloaded(m.id) else ""
            self._model_combo.addItem(f"{m.name} — ~{m.size_mb} MB{installed}", m.id)
        i = self._model_combo.findData(self._selected_model) if self._model_chosen else -1
        if i < 0:
            for m in models:
                if is_downloaded(m.id):
                    i = self._model_combo.findData(m.id)
                    if i >= 0:
                        break
        if i < 0:
            i = self._model_combo.findData("base.en")
        if i >= 0:
            self._model_combo.setCurrentIndex(i)
        lay.addWidget(self._model_combo)

        self._model_hint = QLabel("")
        self._model_hint.setObjectName("Muted")
        self._model_hint.setWordWrap(True)
        self._model_combo.currentIndexChanged.connect(self._update_model_hint)
        self._update_model_hint()
        lay.addWidget(self._model_hint)

        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.hide()
        lay.addWidget(self._progress)
        note = QLabel(
            "Base English is the lightweight ~142 MB default. Small English (~464 MB) "
            "is a stronger upgrade for casual speech and accents."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def _update_model_hint(self, _index: int = 0) -> None:
        model_id = self._model_combo.currentData() or "base.en"
        entry = self._models_by_id.get(model_id)
        if entry is None:
            self._model_hint.setText("")
            return
        installed = is_downloaded(entry.id)
        state = "Installed — ready offline." if installed else f"Downloads once on first use (~{entry.size_mb} MB)."
        tags = []
        if entry.recommended:
            tags.append("Recommended upgrade")
        tags.append(f"{entry.accuracy} accuracy")
        tags.append(f"{entry.speed} speed")
        extra = f" {entry.notes}" if entry.notes else ""
        self._model_hint.setText(f"{' · '.join(tags)}.\n{state}{extra}")

    def _page_style(self) -> None:
        self._title.setText("Writing style")
        self._subtitle.setText("Speak casually — MOZHI formats the output deterministically, with no LLM.")
        frame, lay = self._make_card()
        lay.addWidget(self._field_label("Default writing style"))
        pills = QHBoxLayout()
        pills.setSpacing(6)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        desc = QLabel("")
        desc.setObjectName("Muted")
        desc.setWordWrap(True)

        def _pick(spec):
            self._selected_style = spec.id
            desc.setText(spec.description)

        for spec in STYLES:
            btn = QPushButton(spec.label)
            btn.setObjectName("PresetChip")
            btn.setCheckable(True)
            btn.setChecked(spec.id == self._selected_style)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c, sp=spec: _pick(sp))
            grp.addButton(btn)
            pills.addWidget(btn)
            if spec.id == self._selected_style:
                desc.setText(spec.description)
        pills.addStretch()
        lay.addLayout(pills)
        lay.addWidget(desc)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def _page_finish(self) -> None:
        self._title.setText("You're all set")
        self._subtitle.setText("Hold your shortcut to pop open the tiny listening pill and speak.")
        frame, lay = self._make_card()

        hero = QHBoxLayout()
        hero.setSpacing(12)
        mark = BrandMark(40)
        mark.set_accent(self._active_theme.accent.hex)
        hero.addWidget(mark)
        hero_text = QLabel("MOZHI is ready. Your voice stays on this PC.")
        hero_text.setStyleSheet("font-size: 14px; font-weight: 600;")
        hero_text.setWordWrap(True)
        hero.addWidget(hero_text, 1)
        lay.addLayout(hero)

        for label, keys in (
            ("Hold to listen", ("Win", "Shift")),
            ("Hands-free toggle", ("Win", "Shift", "Space")),
            ("Cancel", ("Esc",)),
        ):
            row = QHBoxLayout()
            l = QLabel(label)
            row.addWidget(l)
            row.addStretch()
            for i, k in enumerate(keys):
                if i:
                    plus = QLabel("+"); plus.setObjectName("Muted")
                    row.addWidget(plus)
                cap = QLabel(k); cap.setObjectName("Keycap")
                row.addWidget(cap)
            lay.addLayout(row)
        note = QLabel(
            "You can change the theme, accent color, Flow Bar size, and shortcut "
            "preset anytime in Customize."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addSpacing(6)
        lay.addWidget(note)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def selected_mic_index(self) -> int | None:
        return self._selected_mic

    def selected_model_id(self) -> str:
        return self._selected_model or "base.en"

    def selected_style_id(self) -> str:
        return self._selected_style or "natural"


__all__ = ["OnboardingWizard"]
