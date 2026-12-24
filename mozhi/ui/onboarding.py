"""First-run onboarding wizard: mic, speech model, writing style, finish."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QFrame, QProgressBar, QButtonGroup,
)

from ..audio.devices import input_devices, default_input_device
from ..editing.style import STYLES
from ..speech.models import list_models, is_downloaded
from .theme import build_stylesheet, DEFAULT_THEME_ID, DEFAULT_ACCENT_ID, INK


class OnboardingWizard(QDialog):
    def __init__(self, parent=None, on_complete=None) -> None:
        super().__init__(parent)
        self.on_complete = on_complete
        self.setWindowTitle("Welcome to MOZHI")
        self.setModal(True)
        self.resize(560, 440)
        self.setStyleSheet(build_stylesheet(DEFAULT_THEME_ID, DEFAULT_ACCENT_ID))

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
        self._root.setContentsMargins(28, 26, 28, 24)
        self._root.setSpacing(14)

        self._step_badge = QLabel("")
        self._step_badge.setObjectName("Pill")
        self._root.addWidget(self._step_badge, alignment=Qt.AlignLeft)

        self._title = QLabel("Set up MOZHI")
        self._title.setObjectName("DisplayTitle")
        self._root.addWidget(self._title)

        self._subtitle = QLabel("")
        self._subtitle.setObjectName("PageSubtitle")
        self._subtitle.setWordWrap(True)
        self._root.addWidget(self._subtitle)

        self._page_stack = QVBoxLayout()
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
        lay.setSpacing(12)
        return frame, lay

    def _page_mic(self) -> None:
        self._title.setText("Microphone")
        self._subtitle.setText("MOZHI opens the mic only while you hold Win + Shift.")
        frame, lay = self._make_card()
        lay.addWidget(QLabel("Input device"))
        self._mic_combo = QComboBox()
        self._mic_combo.addItem("System default microphone", None)
        devs = input_devices()
        default_idx = default_input_device()
        for d in devs:
            label = d["name"] + (" (default)" if d.get("is_default") else "")
            self._mic_combo.addItem(label, d["index"])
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
        lay.addWidget(hint)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def _page_model(self) -> None:
        self._title.setText("Speech model")
        self._subtitle.setText("Downloads once and runs 100% offline.")
        frame, lay = self._make_card()
        self._model_combo = QComboBox()
        models = list_models()
        for m in models:
            tag = " · Recommended" if m.recommended else ""
            status = "  ✓ Installed" if is_downloaded(m.id) else ""
            self._model_combo.addItem(f"{m.name} ({m.accuracy}) — ~{m.size_mb} MB{tag}{status}", m.id)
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
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.hide()
        lay.addWidget(self._progress)
        note = QLabel("Base English is the lightweight ~140 MB default. Small English (~464 MB) gives stronger accuracy on casual speech and accents.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch()
        self._page_stack.addWidget(frame)

    def _page_style(self) -> None:
        self._title.setText("Writing style")
        self._subtitle.setText("Speak casually — MOZHI can output polished, formal prose automatically.")
        frame, lay = self._make_card()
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
        self._title.setText("Ready")
        self._subtitle.setText("Hold Win + Shift to pop open the tiny listening pill and speak.")
        frame, lay = self._make_card()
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
        note = QLabel("You can change the theme, accent color, pill size, and shortcut preset anytime in Customize.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addSpacing(8)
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
