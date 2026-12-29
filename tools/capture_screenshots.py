"""Generate the README screenshots from synthetic demo data.

The script:
  * uses a temporary SQLite database (never the real %LOCALAPPDATA% data),
  * renders with Qt's off-screen attribute so no window appears on screen,
  * never opens the microphone, clipboard, global hotkeys, or network,
  * writes PNGs into docs/screenshots/.

Run from the repository root:

    python tools/capture_screenshots.py
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from mozhi.core.bus import EventBus
from mozhi.core.state import Session
from mozhi.editing import TextEditor
from mozhi.storage.db import connect
from mozhi.storage.repositories import DictationRepository, DictionaryRepository
from mozhi.ui.hub.main_window import HubWindow
from mozhi.ui.onboarding import OnboardingWizard
from mozhi.ui.theme import APP_ICON_PATH

OUT_DIR = ROOT / "docs" / "screenshots"
WIDTH, HEIGHT = 1180, 760


class DemoTranscriber:
    def active_backend_label(self) -> str:
        return "CPU int8"


class DemoCapture:
    def level(self) -> float:
        return 0.0


class DemoInserter:
    def insert(self, text: str) -> tuple[bool, str | None]:
        return True, None


class DemoOrchestrator:
    def __init__(self, style: str = "formal") -> None:
        self.editor = TextEditor(style=style)
        self.transcriber = DemoTranscriber()
        self.capture = DemoCapture()
        self.inserter = DemoInserter()
        self.session = Session()


class DemoModelManager:
    def ensure(self, model_id: str, callback=None) -> None:  # noqa: ANN001
        if callback is not None:
            callback(True)


def _base_settings(theme: str, accent: str) -> dict[str, str]:
    return {
        "onboarded": "true",
        "model": "base.en",
        "mic_index": "",
        "language": "",
        "device": "auto",
        "beam_size": "5",
        "normalize_audio": "true",
        "hallucination_guard": "true",
        "style": "formal",
        "theme": theme,
        "accent": accent,
        "shortcut_preset": "win_shift",
        "sound_chime": "true",
        "flow_bar_pos": "bottom",
        "flow_bar_idle": "pill",
        "flow_bar_size": "small",
        "flow_bar_opacity": "0.75",
        "flow_bar_show_style": "false",
        "rules_enabled": "true",
        "spoken_punctuation": "true",
        "disfluency": "true",
        "dictionary_vocab": "",
        "typing_fallback": "true",
        "clipboard_restore": "true",
        "auto_copy_no_target": "true",
        "tap_guard_ms": "250",
        "retention": "store",
    }


DEMO_HISTORY = [
    (
        "um quick note to the team the staging build is ready for review and "
        "we should ship the onboarding fix before friday",
        "Quick note to the team: the staging build is ready for review, and we "
        "should ship the onboarding fix before Friday.",
        "rules:concise",
        1180,
        4.6,
    ),
    (
        "hey sam thanks for sending over the draft deck i left a few comments "
        "on the pricing slide and the timeline looks good",
        "Hey Sam, thanks for sending over the draft deck. I left a few comments "
        "on the pricing slide, and the timeline looks good.",
        "rules:casual",
        1040,
        5.9,
    ),
    (
        "uh so the transcript should stay private on this machine period and "
        "never leave the device period",
        "So the transcript should stay private on this machine. And never "
        "leave the device.",
        "rules:natural",
        890,
        4.1,
    ),
]

DEMO_DICTIONARY = [
    ("cube net ease", "Kubernetes"),
    ("post gress", "Postgres"),
    ("moh zhee", "MOZHI"),
    ("sri lanka", "Sri Lanka"),
]


def _seed(conn) -> None:  # noqa: ANN001
    history = DictationRepository(conn)
    for raw, final, method, latency, audio_s in DEMO_HISTORY:
        history.save(raw, final, method, latency, audio_s, "inserted")
    dictionary = DictionaryRepository(conn)
    for heard, replacement in DEMO_DICTIONARY:
        dictionary.add(heard, replacement)


def _save(widget, path: Path) -> None:  # noqa: ANN001
    widget.setAttribute(Qt.WA_DontShowOnScreen, True)
    widget.show()
    QTest.qWait(140)
    path.parent.mkdir(parents=True, exist_ok=True)
    pixmap = widget.grab()
    if not pixmap.save(str(path), "PNG"):
        raise RuntimeError(f"could not write {path}")
    widget.hide()
    print(f"wrote {path.relative_to(ROOT)} ({pixmap.width()}x{pixmap.height()})")


def _make_hub(app: QApplication, conn, theme: str, accent: str) -> HubWindow:  # noqa: ANN001
    settings = _base_settings(theme, accent)
    orchestrator = DemoOrchestrator(style=settings["style"])
    hub = HubWindow(
        app=app,
        bus=EventBus(),
        on_record_toggle=lambda: None,
        on_quit=lambda: None,
        model_manager=DemoModelManager(),
        settings=settings,
        save_setting=lambda key, value: settings.__setitem__(key, value),
        orchestrator=orchestrator,
        conn=conn,
    )
    hub.resize(WIDTH, HEIGHT)
    hub._apply_theme(theme, accent, persist=False)
    return hub


def _show_demo_dictation(hub: HubWindow, raw: str, style: str) -> None:
    editor = TextEditor(style=style)
    final, method, warnings = editor.edit(raw, style=style)
    hub._on_dictation_done(
        {
            "raw": raw,
            "final": final,
            "method": method,
            "style": style,
            "latency_ms": 1120,
            "audio_s": 5.2,
            "engine_ms": 780,
            "inserted": True,
            "auto_copied": False,
            "warnings": warnings,
        }
    )


def main() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("DO_NOT_TRACK", "1")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setWindowIcon(QIcon(APP_ICON_PATH))

    with tempfile.TemporaryDirectory(prefix="mozhi-demo-") as tmp:
        conn = connect(Path(tmp) / "demo.sqlite")
        _seed(conn)

        # 1. Studio — dark (default brand theme)
        hub = _make_hub(app, conn, "obsidian", "ember")
        _show_demo_dictation(
            hub,
            "um quick note to the team the staging build is ready for review and "
            "we should ship the onboarding fix before friday",
            "formal",
        )
        hub._on_status("idle")
        _save(hub, OUT_DIR / "hub-studio-dark.png")

        # 1b. The same page mid-sentence: live waveform and words arriving.
        hub._on_status("recording")
        for i in range(400):
            loud = abs(math.sin(i / 23.0)) * (0.35 + 0.65 * abs(math.sin(i / 3.1)))
            hub._orb.set_state("recording", level=0.045 * loud * loud, phase=i)
        hub._on_partial("Quick note to the team. The staging build is ready for review,")
        hub._meter_timer.stop()
        _save(hub, OUT_DIR / "hub-listening.png")
        hub._on_status("idle")
        hub.deleteLater()

        # 2. Studio — warm light theme
        hub = _make_hub(app, conn, "parchment", "ember")
        _show_demo_dictation(
            hub,
            "hey sam thanks for sending over the draft deck i left a few comments "
            "on the pricing slide and the timeline looks good",
            "casual",
        )
        hub._on_status("idle")
        _save(hub, OUT_DIR / "hub-studio-light.png")
        hub.deleteLater()

        # 3. History
        hub = _make_hub(app, conn, "obsidian", "ember")
        hub._switch_page(HubWindow.PAGE_HISTORY)
        if hub._history_list.count():
            hub._history_list.setCurrentRow(0)
        _save(hub, OUT_DIR / "hub-history.png")
        hub.deleteLater()

        # 4. Customize (midnight + violet to show range)
        hub = _make_hub(app, conn, "midnight", "violet")
        hub._switch_page(HubWindow.PAGE_CUSTOMIZE)
        _save(hub, OUT_DIR / "hub-customize.png")
        hub.deleteLater()

        # 5. Models
        hub = _make_hub(app, conn, "obsidian", "ember")
        hub._switch_page(HubWindow.PAGE_MODELS)
        _save(hub, OUT_DIR / "hub-models.png")
        hub.deleteLater()

        # 6. Settings
        hub = _make_hub(app, conn, "obsidian", "ember")
        hub._switch_page(HubWindow.PAGE_SETTINGS)
        _save(hub, OUT_DIR / "hub-settings.png")
        hub.deleteLater()

        # 7. About (brand hero + privacy story)
        hub = _make_hub(app, conn, "obsidian", "ember")
        hub._switch_page(HubWindow.PAGE_ABOUT)
        _save(hub, OUT_DIR / "hub-about.png")
        hub.deleteLater()

        # 8. Onboarding (first step) — synthetic device names only.
        wizard = OnboardingWizard(
            devices=[
                {"index": 0, "name": "Studio USB Microphone"},
                {"index": 1, "name": "Laptop Array Microphone"},
                {"index": 2, "name": "Wireless Headset"},
            ],
            default_device_index=0,
        )
        wizard._show_page(1)
        _save(wizard, OUT_DIR / "onboarding.png")
        wizard.deleteLater()

        conn.close()
    app.processEvents()


if __name__ == "__main__":
    main()
