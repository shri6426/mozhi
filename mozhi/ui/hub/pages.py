"""Hub page layout. Behaviour lives in main_window.HubWindow."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QListWidget, QProgressBar, QPushButton, QScrollArea, QSlider, QStackedWidget,
    QTableWidget, QTextEdit, QVBoxLayout, QWidget,
)

from ... import __version__
from ...editing.style import STYLES, normalize_style
from ...hotkeys.chords import list_shortcut_presets
from ...platform.paths import logs_dir, models_dir
from ..theme import ACCENTS, SYSTEM_THEME_ID, THEMES
from .widgets import (
    BrandMark, FlowBarPreview, HistoryDelegate, SwatchDot, Switch, ThemeTile, VoiceLine,
)

PAGE_MARGINS = (44, 36, 44, 28)
READING_WIDTH = 820

LANGUAGES = (
    ("Detect automatically", ""), ("Tamil", "ta"), ("English", "en"), ("Hindi", "hi"),
    ("Telugu", "te"), ("Malayalam", "ml"), ("Kannada", "kn"), ("Bengali", "bn"),
    ("Marathi", "mr"), ("Gujarati", "gu"), ("Punjabi", "pa"), ("Urdu", "ur"),
    ("Arabic", "ar"), ("Chinese", "zh"), ("Dutch", "nl"), ("French", "fr"),
    ("German", "de"), ("Indonesian", "id"), ("Italian", "it"), ("Japanese", "ja"),
    ("Korean", "ko"), ("Polish", "pl"), ("Portuguese", "pt"), ("Russian", "ru"),
    ("Spanish", "es"), ("Turkish", "tr"), ("Ukrainian", "uk"), ("Vietnamese", "vi"),
)


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def _button(text: str, name: str, on_click) -> QPushButton:
    btn = QPushButton(text)
    btn.setObjectName(name)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFocusPolicy(Qt.TabFocus)
    btn.clicked.connect(lambda _checked=False: on_click())
    return btn


def _divider(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("VDivider" if vertical else "Divider")
    return line


class PagesMixin:
    # ------------------------------------------------------------ shared pieces
    def _page(self) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(14)
        return page, lay

    def _scroll_page(self) -> tuple[QScrollArea, QVBoxLayout]:
        """Scrolling page whose content keeps a comfortable reading width."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer = QWidget()
        row = QHBoxLayout(outer)
        row.setContentsMargins(*PAGE_MARGINS)
        inner = QWidget()
        inner.setMaximumWidth(READING_WIDTH)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        row.addWidget(inner, 1)
        row.addStretch(0)
        scroll.setWidget(outer)
        return scroll, lay

    def _page_header(self, title: str, subtitle: str = "") -> QHBoxLayout:
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(_label(title, "DisplayTitle"))
        if subtitle:
            col.addWidget(_label(subtitle, "PageSubtitle", wrap=True))
        hdr.addLayout(col, 1)
        return hdr

    def _section(self, lay: QVBoxLayout, title: str) -> None:
        lay.addSpacing(20)
        lay.addWidget(_label(title, "SectionTitle"))

    def _row(self, lay: QVBoxLayout, title: str, desc: str, control: QWidget) -> QLabel:
        """Label and explanation on the left, control on the right, rule above."""
        lay.addWidget(_divider())
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(28)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = _label(title, "RowTitle")
        note = _label(desc, "Muted", wrap=True)
        note.setVisible(bool(desc))
        col.addStretch()
        col.addWidget(name)
        col.addWidget(note)
        col.addStretch()
        row.addLayout(col, 1)
        row.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)
        lay.addLayout(row)
        name.setBuddy(control)
        control.setAccessibleName(title)
        return note

    def _switch(self, lay, title: str, desc: str, key: str, default: str = "true", then=None) -> Switch:
        sw = Switch()
        sw.setChecked(self.settings.get(key, default) == "true")

        def changed(on: bool) -> None:
            self._save(key, "true" if on else "false")
            if then is not None:
                then(on)

        sw.toggled.connect(changed)
        self._row(lay, title, desc, sw)
        self._switches.append(sw)
        return sw

    def _choice(self, lay, title: str, desc: str, key: str, options, default: str, then=None) -> QComboBox:
        cb = QComboBox()
        cb.setMinimumWidth(220)
        for label, value in options:
            cb.addItem(label, value)
        idx = cb.findData(str(self.settings.get(key, default)))
        cb.setCurrentIndex(idx if idx >= 0 else max(0, cb.findData(default)))

        def changed(_i: int) -> None:
            value = str(cb.currentData() or "")
            self._save(key, value)
            if then is not None:
                then(value)

        cb.currentIndexChanged.connect(changed)
        cb.wheelEvent = lambda e: e.ignore()  # scrolling the page must not change settings
        self._row(lay, title, desc, cb)
        return cb

    # ------------------------------------------------------------ rail
    def _build_rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedWidth(196)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(12, 22, 12, 18)
        lay.setSpacing(2)

        brand = QHBoxLayout()
        brand.setContentsMargins(10, 0, 0, 0)
        brand.setSpacing(10)
        self._brand_mark = BrandMark(26)
        brand.addWidget(self._brand_mark)
        brand.addWidget(_label("MOZHI", "Wordmark"))
        brand.addStretch()
        lay.addLayout(brand)
        lay.addSpacing(22)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        spec = (
            ("dictate", "Dictate", self.PAGE_DICTATE),
            ("history", "History", self.PAGE_HISTORY),
            ("dictionary", "Dictionary", self.PAGE_DICTIONARY),
            ("models", "Models", self.PAGE_MODELS),
            ("customize", "Appearance", self.PAGE_CUSTOMIZE),
            ("settings", "Settings", self.PAGE_SETTINGS),
            ("about", "About", self.PAGE_ABOUT),
        )
        for icon_name, label, idx in spec:
            btn = _button(label, "NavBtn", lambda i=idx: self._switch_page(i))
            btn.setCheckable(True)
            self._nav_group.addButton(btn)
            self._nav_buttons.append((icon_name, btn))
            if icon_name == "about":
                lay.addStretch()
            lay.addWidget(btn)

        lay.addSpacing(10)
        status = QHBoxLayout()
        status.setContentsMargins(12, 0, 0, 0)
        status.setSpacing(8)
        self._rail_dot = QLabel("●")
        status.addWidget(self._rail_dot, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        self._rail_state = _label("Ready", "RowTitle")
        self._rail_model = _label("", "Muted", wrap=True)
        col.addWidget(self._rail_state)
        col.addWidget(self._rail_model)
        status.addLayout(col, 1)
        lay.addLayout(status)
        return rail

    # ------------------------------------------------------------ Dictate
    def _build_dictate_page(self) -> QWidget:
        page, lay = self._page()
        lay.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(16)
        self._dictate_status = _label("", "Hero")
        top.addWidget(self._dictate_status, 1)
        self._rec_timer_label = _label("", "Timer")
        top.addWidget(self._rec_timer_label, 0, Qt.AlignVCenter)
        self._btn_listen = _button("Start listening", "Primary", lambda: self.on_record_toggle())
        self._btn_listen.setMinimumWidth(130)
        top.addWidget(self._btn_listen, 0, Qt.AlignVCenter)
        lay.addLayout(top)

        self._sub_stack = QStackedWidget()
        self._sub_stack.setFixedHeight(32)
        keys = QWidget()
        self._keys_container = QHBoxLayout(keys)
        self._keys_container.setContentsMargins(0, 2, 0, 0)
        self._keys_container.setSpacing(8)
        self._dictate_sub = _label("", "PageSubtitle")
        self._sub_stack.addWidget(keys)
        self._sub_stack.addWidget(self._dictate_sub)
        lay.addSpacing(4)
        lay.addWidget(self._sub_stack)

        self._orb = VoiceLine()
        self._orb.clicked.connect(lambda: self.on_record_toggle())
        lay.addWidget(self._orb)

        self._views = QStackedWidget()
        self._dictate_final = QTextEdit()
        self._dictate_final.setObjectName("Transcript")
        self._dictate_final.setPlaceholderText("What you say appears here, ready to edit.")
        self._dictate_raw = QTextEdit()
        self._dictate_raw.setObjectName("Transcript")
        self._dictate_raw.setPlaceholderText(
            "Your exact words appear here. Type something to see how a style changes it."
        )
        for box in (self._dictate_final, self._dictate_raw):
            box.setAcceptRichText(False)
            box.setTabChangesFocus(True)
            box.document().setDocumentMargin(0)
            self._views.addWidget(box)
        self._dictate_final.textChanged.connect(self._update_dictate_actions)
        self._dictate_raw.textChanged.connect(self._raw_timer.start)
        lay.addWidget(self._views, 1)
        lay.addSpacing(10)

        actions = QHBoxLayout()
        actions.setSpacing(4)
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        for i, (text, tip) in enumerate((
            ("Tidied", "The text MOZHI inserts"), ("As spoken", "Exactly what was heard"),
        )):
            b = _button(text, "Choice", lambda n=i: self._views.setCurrentIndex(n))
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setToolTip(tip)
            self._view_group.addButton(b, i)
            actions.addWidget(b)
        self._final_meta_badge = _label("", "Muted")
        actions.addSpacing(8)
        actions.addWidget(self._final_meta_badge)
        actions.addStretch()
        self._btn_dictate_clear = _button("Clear", "Ghost", self._clear_dictate_boxes)
        self._btn_dictate_copy = _button("Copy", "", self._copy_final)
        self._btn_dictate_insert = _button("Insert", "", self._reinsert_final)
        self._btn_dictate_insert.setToolTip("Put this text into the app you were last using")
        for b in (self._btn_dictate_clear, self._btn_dictate_copy, self._btn_dictate_insert):
            b.setEnabled(False)
            actions.addWidget(b)
            actions.addSpacing(4)
        lay.addLayout(actions)
        lay.addSpacing(18)
        lay.addWidget(_divider())
        lay.addSpacing(12)

        foot = QHBoxLayout()
        foot.setSpacing(2)
        self._style_group = QButtonGroup(self)
        self._style_group.setExclusive(True)
        foot.addWidget(_label("Writing style", "RowTitle"))
        foot.addSpacing(10)
        for spec in STYLES:
            btn = _button(spec.label, "Choice", lambda sid=spec.id: self._select_style(sid))
            btn.setCheckable(True)
            btn.setToolTip(spec.description)
            self._style_group.addButton(btn)
            self._style_buttons[spec.id] = btn
            foot.addWidget(btn)
        foot.addStretch()
        lay.addLayout(foot)
        lay.addSpacing(4)
        self._style_desc = _label("", "Muted", wrap=True)
        lay.addWidget(self._style_desc)
        return page

    # ------------------------------------------------------------ History
    def _build_history_page(self) -> QWidget:
        page, lay = self._page()
        hdr = self._page_header("History")
        self._telemetry_line = _label("", "PageSubtitle", wrap=True)
        hdr.itemAt(0).layout().addWidget(self._telemetry_line)
        self._btn_clear_history = _button("Delete all", "Danger", self._clear_history)
        hdr.addWidget(self._btn_clear_history, 0, Qt.AlignTop)
        lay.addLayout(hdr)
        lay.addSpacing(6)

        self._history_search = QLineEdit()
        self._history_search.setPlaceholderText("Search what you've said")
        self._history_search.setClearButtonEnabled(True)
        self._history_search.textChanged.connect(self._refresh_history)
        lay.addWidget(self._history_search)

        self._history_stack = QStackedWidget()
        body = QWidget()
        split = QHBoxLayout(body)
        split.setContentsMargins(0, 0, 0, 0)
        split.setSpacing(0)
        self._history_list = QListWidget()
        self._history_list.setMouseTracking(True)
        self._history_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._history_delegate = HistoryDelegate(self._history_list)
        self._history_list.setItemDelegate(self._history_delegate)
        self._history_list.currentRowChanged.connect(lambda _r: self._on_history_selected())
        split.addWidget(self._history_list, 5)
        split.addWidget(_divider(vertical=True))

        detail = QWidget()
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(26, 12, 0, 0)
        dl.setSpacing(10)
        self._hist_final_view = QTextEdit()
        self._hist_final_view.setObjectName("Reader")
        self._hist_final_view.setReadOnly(True)
        self._hist_final_view.document().setDocumentMargin(0)
        dl.addWidget(self._hist_final_view, 3)
        dl.addWidget(_label("As spoken", "Muted"))
        self._hist_raw_view = QTextEdit()
        self._hist_raw_view.setObjectName("Reader")
        self._hist_raw_view.setReadOnly(True)
        self._hist_raw_view.document().setDocumentMargin(0)
        dl.addWidget(self._hist_raw_view, 2)
        row = QHBoxLayout()
        self._btn_hist_del = _button("Delete", "Danger", self._delete_selected_history)
        self._btn_hist_copy = _button("Copy", "", self._copy_selected_history)
        self._btn_hist_insert = _button("Insert", "Primary", self._reinsert_selected_history)
        row.addWidget(self._btn_hist_del)
        row.addStretch()
        row.addWidget(self._btn_hist_copy)
        row.addWidget(self._btn_hist_insert)
        dl.addLayout(row)
        split.addWidget(detail, 6)
        self._history_stack.addWidget(body)
        self._history_empty = _label("", "EmptyState", wrap=True)
        self._history_empty.setAlignment(Qt.AlignCenter)
        self._history_stack.addWidget(self._history_empty)
        lay.addWidget(self._history_stack, 1)
        return page

    # ------------------------------------------------------------ Dictionary
    def _build_dictionary_page(self) -> QWidget:
        page, lay = self._page()
        lay.addLayout(self._page_header(
            "Dictionary", "Teach MOZHI the names and terms it keeps getting wrong.",
        ))
        self._section(lay, "Always replace")
        lay.addWidget(_label("When MOZHI hears the first phrase, it writes the second.", "Muted"))
        add = QHBoxLayout()
        add.setSpacing(8)
        self._rep_src = QLineEdit()
        self._rep_src.setPlaceholderText("Heard, such as cube net ease")
        self._rep_dst = QLineEdit()
        self._rep_dst.setPlaceholderText("Written, such as Kubernetes")
        for box in (self._rep_src, self._rep_dst):
            box.returnPressed.connect(self._add_replacement)
            add.addWidget(box, 1)
        add.addWidget(_button("Add", "Primary", self._add_replacement))
        lay.addLayout(add)

        self._rep_table = QTableWidget(0, 3)
        self._rep_table.horizontalHeader().setVisible(False)
        rh = self._rep_table.horizontalHeader()
        rh.setSectionResizeMode(0, QHeaderView.Stretch)
        rh.setSectionResizeMode(1, QHeaderView.Stretch)
        rh.setSectionResizeMode(2, QHeaderView.Fixed)
        self._rep_table.setColumnWidth(2, 100)
        self._rep_table.verticalHeader().setVisible(False)
        self._rep_table.verticalHeader().setDefaultSectionSize(46)
        self._rep_table.setShowGrid(False)
        self._rep_table.setSelectionMode(QAbstractItemView.NoSelection)
        self._rep_table.setFocusPolicy(Qt.NoFocus)
        self._rep_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._rep_empty = self._make_empty_state(self._rep_table, "")
        lay.addWidget(self._rep_table, 3)

        self._section(lay, "Words to listen for")
        self._vocab_note = _label("", "Muted", wrap=True)
        lay.addWidget(self._vocab_note)
        self._dict_vocab = QTextEdit()
        self._dict_vocab.setAcceptRichText(False)
        self._dict_vocab.setPlaceholderText("Kubernetes\nPostgreSQL\nChennai")
        self._dict_vocab.setPlainText(self.settings.get("dictionary_vocab", ""))
        self._dict_vocab.setMinimumHeight(92)
        self._dict_vocab.textChanged.connect(
            lambda: self._save("dictionary_vocab", self._dict_vocab.toPlainText())
        )
        lay.addWidget(self._dict_vocab, 2)
        return page

    # ------------------------------------------------------------ Models
    def _build_models_page(self) -> QWidget:
        from ...speech.models import list_models

        scroll, lay = self._scroll_page()
        hdr = self._page_header(
            "Models", "The engine that turns speech into text. Download one once and it works offline.",
        )
        hdr.addWidget(_button("Open folder", "Ghost", lambda: self._open_folder(models_dir())), 0, Qt.AlignTop)
        lay.addLayout(hdr)
        self._model_note = _label("", "Muted", wrap=True)
        self._model_progress = QProgressBar()
        self._model_progress.hide()
        lay.addWidget(self._model_progress)
        lay.addWidget(self._model_note)

        for title, language in (("English", "en"), ("Tamil, Hindi and other languages", "multi")):
            self._section(lay, title)
            entries = [m for m in list_models() if m.language == language]
            entries.sort(key=lambda m: not m.recommended)
            for m in entries:
                btn = _button("Download", "", lambda mid=m.id: self._download_model(mid))
                btn.setMinimumWidth(104)
                size = f"{m.size_mb / 1000:.1f} GB" if m.size_mb >= 1000 else f"{m.size_mb} MB"
                name = m.name + (" (recommended)" if m.recommended else "")
                self._row(
                    lay, name,
                    f"{m.notes} Speed: {m.speed.lower()}. Accuracy: {m.accuracy.lower()}. {size}.", btn,
                )
                self._model_buttons[m.id] = btn
        lay.addStretch()
        return scroll

    # ------------------------------------------------------------ Appearance
    def _build_customize_page(self) -> QWidget:
        scroll, lay = self._scroll_page()
        lay.addLayout(self._page_header("Appearance"))

        self._section(lay, "Theme")
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        for tid in THEMES:
            tile = ThemeTile(tid)
            tile.clicked.connect(lambda _c=False, th=tid: self._pick_theme(th))
            self._theme_tiles[tid] = tile
            tiles.addWidget(tile, 1)
        lay.addLayout(tiles)
        lay.addSpacing(4)
        self._sw_system = Switch()
        self._sw_system.setChecked(self._theme_id == SYSTEM_THEME_ID)
        self._sw_system.toggled.connect(self._on_system_theme_toggled)
        self._switches.append(self._sw_system)
        self._row(lay, "Match Windows", "Use Paper when Windows is light and Ink when it is dark.", self._sw_system)

        dots = QWidget()
        dl = QHBoxLayout(dots)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(4)
        for aid, spec in ACCENTS.items():
            dot = SwatchDot(aid, spec.hex, spec.name, size=22)
            dot.clicked.connect(lambda _c=False, a=aid: self._apply_theme(self._theme_id, a))
            self._cust_swatches[aid] = dot
            dl.addWidget(dot)
        self._row(lay, "Accent color", "Used while MOZHI is listening and on the main button.", dots)

        self._section(lay, "Flow Bar")
        lay.addWidget(_label("The small pill that floats over your other apps while you talk.", "Muted"))
        self._fb_preview = FlowBarPreview()
        lay.addWidget(self._fb_preview)
        prev = QHBoxLayout()
        prev.setSpacing(2)
        grp = QButtonGroup(self)
        for label, key in (
            ("Listening", "recording"), ("Transcribing", "processing"), ("Inserted", "done"), ("Resting", "idle"),
        ):
            b = _button(label, "Choice", lambda k=key: self._fb_preview.configure(state=k))
            b.setCheckable(True)
            b.setChecked(key == "recording")
            grp.addButton(b)
            prev.addWidget(b)
        prev.addStretch()
        lay.addLayout(prev)

        bar = lambda name: (lambda v: self._flow_bar is not None and getattr(self._flow_bar, name)(v))  # noqa: E731

        def both(name):
            def apply(v) -> None:
                bar(name)(v)
                self._sync_preview()
            return apply

        self._choice(lay, "Position", "", "flow_bar_pos", (
            ("Bottom center", "bottom"), ("Top center", "top"),
            ("Near the cursor", "cursor"), ("Never show it", "hidden"),
        ), "bottom", then=bar("set_placement"))
        self._choice(lay, "When resting", "", "flow_bar_idle", (
            ("Small sliver", "pill"), ("Dot", "dot"), ("Hidden", "hidden"),
        ), "pill", then=both("set_idle_mode"))
        self._choice(lay, "Size", "", "flow_bar_size", (
            ("Small", "tiny"), ("Medium", "small"), ("Large", "medium"),
        ), "small", then=both("set_size_mode"))

        self._sl_fb_opacity = QSlider(Qt.Horizontal)
        self._sl_fb_opacity.setRange(25, 100)
        self._sl_fb_opacity.setFixedWidth(220)
        self._sl_fb_opacity.setValue(
            int(round(self._safe_float(self.settings.get("flow_bar_opacity", "0.75"), 0.75) * 100))
        )
        self._sl_fb_opacity.valueChanged.connect(self._on_fb_opacity_changed)
        self._row(lay, "Resting opacity", "", self._sl_fb_opacity)
        self._switch(
            lay, "Show the writing style", "Adds the first letter of the current style to the pill.",
            "flow_bar_show_style", "false", then=both("set_show_style_tag"),
        )
        lay.addStretch()
        return scroll

    # ------------------------------------------------------------ Settings
    def _build_settings_page(self) -> QWidget:
        scroll, lay = self._scroll_page()
        lay.addLayout(self._page_header("Settings"))

        self._section(lay, "Shortcut")
        chips = QWidget()
        cl = QHBoxLayout(chips)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        grp = QButtonGroup(self)
        for preset in list_shortcut_presets():
            btn = _button(preset.label, "PresetChip", lambda pid=preset.id: self._select_shortcut_preset(pid))
            btn.setCheckable(True)
            grp.addButton(btn)
            self._shortcut_chips[preset.id] = btn
            cl.addWidget(btn)
        self._row(lay, "Hold to talk", "Add Space to keep listening hands-free.", chips)
        self._switch(lay, "Sounds", "A soft chime when listening starts and stops.", "sound_chime")

        self._section(lay, "Microphone")
        mic = QWidget()
        ml = QHBoxLayout(mic)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        self._cb_mic = QComboBox()
        self._cb_mic.setFixedWidth(250)
        self._cb_mic.wheelEvent = lambda e: e.ignore()
        ml.addWidget(self._cb_mic)
        ml.addWidget(_button("Refresh", "Ghost", self._fill_mic_combo))
        self._btn_test_mic = _button("Test", "", self._test_mic)
        ml.addWidget(self._btn_test_mic)
        self._mic_note = self._row(
            lay, "Input", "MOZHI only opens the microphone while you are dictating.", mic
        )
        self._fill_mic_combo()
        self._cb_mic.currentIndexChanged.connect(self._on_mic_changed)
        self._mic_test_bar = QProgressBar()
        self._mic_test_bar.setRange(0, 100)
        self._mic_test_bar.hide()
        lay.addWidget(self._mic_test_bar)
        self._switch(
            lay, "Boost quiet microphones", "Evens out volume and removes low hum.", "normalize_audio",
        )

        self._section(lay, "Speech")
        self._choice(
            lay, "Language", "Needs a model from the multilingual list. English models ignore this.",
            "language", LANGUAGES, "",
        )
        self._switch(
            lay, "Transcribe while I talk",
            "Text is nearly ready when you let go. Uses more processor while you speak.",
            "live_transcription",
        )
        self._choice(lay, "Effort", "Whisper models only. Thorough is slower.", "beam_size", (
            ("Quick", "1"), ("Balanced", "5"), ("Thorough", "8"),
        ), "5")
        self._choice(lay, "Run on", "An NVIDIA card speeds up Whisper models.", "device", (
            ("Best available", "auto"), ("Processor", "cpu"), ("NVIDIA graphics card", "cuda"),
        ), "auto")
        self._switch(
            lay, "Ignore phantom phrases",
            "Drops text such as \u201cThank you\u201d that speech models invent during silence.",
            "hallucination_guard",
        )

        self._section(lay, "Writing")
        self._cb_style = QComboBox()
        self._cb_style.setMinimumWidth(220)
        for spec in STYLES:
            self._cb_style.addItem(spec.label, spec.id)
        i = self._cb_style.findData(normalize_style(self.settings.get("style", "natural")))
        self._cb_style.setCurrentIndex(max(0, i))
        self._cb_style.wheelEvent = lambda e: e.ignore()
        self._cb_style.currentIndexChanged.connect(
            lambda _i: self._select_style(str(self._cb_style.currentData()))
        )
        self._row(lay, "Style", "", self._cb_style)
        self._switch(lay, "Tidy up text", "Fixes spacing and capitals, removes ums.", "rules_enabled")
        self._switch(
            lay, "Spoken punctuation", "Say \u201ccomma\u201d, \u201cperiod\u201d or \u201cnew line\u201d.",
            "spoken_punctuation",
        )
        self._switch(
            lay, "Fix stumbles", "Removes repeats and handles \u201cno wait\u201d corrections.", "disfluency",
        )

        self._section(lay, "Inserting text")
        self._switch(
            lay, "Paste, then restore the clipboard",
            "Works with plain text. Images and formatted text on your clipboard are never touched.",
            "clipboard_restore",
        )
        self._switch(
            lay, "Type when pasting is blocked", "Sends the text as keystrokes instead.", "typing_fallback",
        )
        self._switch(
            lay, "Copy when there is nowhere to type",
            "If no text box is focused, the text goes to your clipboard.", "auto_copy_no_target",
        )

        self._section(lay, "Privacy")
        self._choice(
            lay, "Keep history", "History stays on this PC. Choosing Never deletes what is stored now.",
            "retention", (("Until I delete it", "store"), ("For 24 hours", "24h"), ("Never", "never")), "store",
        )
        self._row(
            lay, "Logs", "Timings and errors only. They never contain what you said.",
            _button("Open folder", "", lambda: self._open_folder(logs_dir())),
        )
        lay.addStretch()
        return scroll

    # ------------------------------------------------------------ About
    def _build_about_page(self) -> QWidget:
        scroll, lay = self._scroll_page()
        lay.setSpacing(14)
        self._about_mark = BrandMark(52)
        lay.addWidget(self._about_mark)
        lay.addSpacing(6)
        lay.addWidget(_label("Your voice stays on this PC.", "Hero", wrap=True))
        body = _label(
            "MOZHI listens only while you hold the shortcut. Your speech is turned into text by a "
            "model running on your own processor, tidied by fixed rules, and placed in the app you "
            "were using. There is no account, no cloud and no tracking.", "Words", wrap=True,
        )
        lay.addWidget(body)
        self._section(lay, "Good to know")
        for title, text in (
            ("Password boxes", "MOZHI won't type into Windows password boxes. It can't always "
             "recognise the ones on web pages, so avoid dictating there."),
            ("Apps running as administrator", "Windows blocks MOZHI from typing into them unless "
             "MOZHI runs as administrator too."),
            ("When it goes online", "Only to download a speech model you choose."),
        ):
            lay.addWidget(_divider())
            lay.addWidget(_label(title, "RowTitle"))
            lay.addWidget(_label(text, "Muted", wrap=True))
        self._section(lay, "Credits")
        lay.addWidget(_label(
            f"MOZHI {__version__}. Free and open source under the MIT License.\n"
            "Built with Python, PySide6, Faster-Whisper, ONNX Runtime, Silero VAD and SQLite.\n"
            "Parakeet speech model by NVIDIA, used under CC BY 4.0.", "Muted", wrap=True,
        ))
        lay.addStretch()
        return scroll


__all__ = ["PagesMixin"]
