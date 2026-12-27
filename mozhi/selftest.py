"""Headless-ish self-test used for packaged builds and release smoke tests.

Run with ``python -m mozhi --self-test`` or ``MOZHI.exe --self-test``. It
checks that bundled modules/assets load and core text fixes behave, without
touching the microphone, clipboard, global hotkeys, or the single-instance
mutex.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable


def _check_platform() -> tuple[bool, str]:
    import win32clipboard  # noqa: F401
    import win32con  # noqa: F401
    import win32gui  # noqa: F401
    return True, "pywin32 clipboard/gui modules import"


def _check_speech_stack() -> tuple[bool, str]:
    import av  # noqa: F401
    import ctranslate2  # noqa: F401
    import faster_whisper
    from faster_whisper.utils import download_model  # noqa: F401
    from huggingface_hub import hf_hub_download, snapshot_download  # noqa: F401
    import onnxruntime  # noqa: F401
    import sounddevice  # noqa: F401
    import tokenizers  # noqa: F401

    assets = Path(faster_whisper.__file__).resolve().parent / "assets"
    vad = assets / "silero_vad_v6.onnx"
    if not vad.is_file():
        return False, f"missing bundled Silero VAD asset: {vad}"
    return True, "faster-whisper/ctranslate2/onnxruntime/av/sounddevice + VAD asset"


def _check_qt_ui() -> tuple[bool, str]:
    from PySide6.QtWidgets import QApplication, QLabel

    from .ui import theme

    app = QApplication.instance() or QApplication([])
    label = QLabel("MOZHI")
    try:
        css = theme.build_stylesheet(theme.DEFAULT_THEME_ID, theme.DEFAULT_ACCENT_ID)
        if "QCheckBox" not in css:
            return False, "stylesheet missing widget rules"
        for svg_path in (
            theme._CHECK_SVG,
            theme._CHECK_DARK_SVG,
            theme._CHEVRON_LIGHT_SVG,
            theme._CHEVRON_DARK_SVG,
        ):
            if not Path(svg_path).is_file():
                return False, f"missing bundled SVG asset: {svg_path}"
        if not Path(theme.APP_ICON_PATH).is_file():
            return False, f"missing bundled app icon: {theme.APP_ICON_PATH}"
        app.processEvents()
        return label.text() == "MOZHI", "Qt widgets + stylesheet + SVG assets + app icon"
    finally:
        label.deleteLater()


def _check_editing() -> tuple[bool, str]:
    import importlib.util

    from .editing.rules import apply_rules
    from .editing.style import apply_style

    if importlib.util.find_spec("mozhi.editing.llm") is not None:
        return False, "unexpected bundled LLM client"
    if importlib.util.find_spec("mozhi.editing.prompts") is not None:
        return False, "unexpected bundled LLM prompt templates"
    period_case = "The training period was hard."
    root_cause = "We need to find the root cause."
    if apply_rules(period_case).final_text != period_case:
        return False, "spoken-punctuation guard regression"
    if apply_style(root_cause, "formal") != root_cause:
        return False, "formal style regression on 'root cause'"
    return True, "deterministic rules + styles preserve ordinary English; no LLM client"


def _check_storage_paths() -> tuple[bool, str]:
    from .platform.paths import data_dir, logs_dir, models_dir

    # Do not create directories here; just ensure path resolution works.
    return all(isinstance(p, Path) for p in (data_dir(), logs_dir(), models_dir())), "app data paths resolve"


def run_self_test() -> int:
    checks: list[tuple[str, Callable[[], tuple[bool, str]]]] = [
        ("platform", _check_platform),
        ("speech_stack", _check_speech_stack),
        ("qt_ui", _check_qt_ui),
        ("editing", _check_editing),
        ("storage_paths", _check_storage_paths),
    ]
    failed = 0
    for name, fn in checks:
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
        if not ok:
            failed += 1
    print(f"self-test: {len(checks) - failed}/{len(checks)} checks passed", flush=True)
    return 1 if failed else 0


__all__ = ["run_self_test"]
