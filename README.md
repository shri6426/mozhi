# MOZHI

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform: Windows 10/11](https://img.shields.io/badge/platform-Windows%2010%2F11-blue.svg)](#requirements)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](#requirements)

**Offline-first, privacy-first voice dictation for Windows.**

Hold a shortcut, speak, release — clean, polished text appears in the app you are
already using. No account, no cloud, no telemetry, and no audio leaves your PC.
MOZHI is free and open source under the [MIT License](LICENSE).

## Highlights

- **Push-to-talk:** hold `Win + Shift`, speak, release. Four shortcut presets are
  available in **Customize** (`Win+Shift`, `Ctrl+Win`, `Ctrl+Alt`, `Alt+Shift`).
- **Hands-free:** press `Win + Shift + Space` to start and again to stop
  (auto-stops after 5 minutes). The Voice Orb and tray toggle the same mode.
- **Cancel:** press `Esc` while recording, or during processing to discard the
  result before it is inserted.
- **Writing styles:** `Natural`, `Formal`, `Concise`, `Email`, and `Casual`,
  switchable from the Dictate page, tray menu, or onboarding.
- **Local speech recognition:** Faster-Whisper with beam search, hotwords, a
  hallucination guard, audio normalization, and Silero VAD.
- **Dictionary:** custom vocabulary (hotwords) plus automatic text replacements.
- **History:** searchable local history with raw and final transcript previews
  and configurable retention.
- **No LLM or local text-generation model:** cleanup rules and writing styles are
  deterministic and offline. MOZHI does not use Ollama, llama.cpp, LM Studio,
  or any other local/remote LLM.
- **Desktop UI:** sidebar Hub, animated floating Flow Bar with live waveform,
  themes and accents, and onboarding.
- **Careful insertion:** clipboard paste with save/restore, Unicode typing
  fallback, and guards for native password fields, elevated windows, and
  MOZHI's own windows.

## Requirements

- Windows 10 or 11
- Python 3.10+ (developed and tested on Python 3.14)
- A working microphone
- Internet access for the one-time Whisper speech-model download; fully offline
  after that

## Install and run

### From a GitHub checkout (recommended for development)

```powershell
git clone https://github.com/shri6426/mozhi.git
cd mozhi
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m mozhi
```

### Install directly from GitHub (no checkout)

```powershell
python -m pip install git+https://github.com/shri6426/mozhi.git
python -m mozhi
```

The first launch walks through microphone setup and downloads the Whisper
`base.en` model (~140 MB) into `%LOCALAPPDATA%\MOZHI\models`. You can also
download or switch models later from the **Models** tab.

> **No prebuilt or code-signed release yet.** MOZHI ships as Python source plus
> scripts to build an unsigned Windows bundle locally. `pip install -e .`
> (editable) is best for development/contributing; `pip install git+...`
> installs a regular copy. Both need network access the first time to fetch
> dependencies and build tooling. After that, dictation runs fully offline.

### Build a Windows bundle and installer locally (unsigned)

Requirements: Windows 10/11 x64, 64-bit Python 3.10+, network access for the
build tools, and [Inno Setup 6](https://jrsoftware.org/isinfo.php) for the
installer step (the portable zip is still built without it).

```powershell
python -m pip install -e ".[build]"
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

The script runs the unit tests, builds a PyInstaller `onedir` bundle, verifies
it with `MOZHI.exe --self-test`, and writes:

- `dist\MOZHI-<version>-windows-x64-portable.zip`
- `dist\MOZHI-<version>-windows-x64-setup.exe` (when Inno Setup is found)
- `dist\SHA256SUMS.txt`

The installer is per-user (`%LOCALAPPDATA%\Programs\MOZHI`) and needs no admin
rights. User data and models in `%LOCALAPPDATA%\MOZHI` are preserved on
uninstall. Builds are **not code-signed**, so Windows SmartScreen may warn until
a signing certificate is configured. Pushing a `v*` tag triggers
`.github/workflows/release.yml`, which runs the same build on Windows CI and
attaches the artifacts to a GitHub Release.

## How to dictate

- **Push-to-talk:** hold your shortcut, wait for **Listening…**, speak, then
  release. A quick tap shorter than 250 ms is ignored.
- **Hands-free:** press the hands-free chord (`Win + Shift + Space` by default)
  to start; press it again to stop. A quick double-tap within 450 ms cancels.
- **Cancel:** press `Esc` while recording or transcribing. If transcription is
  already running, MOZHI discards the result instead of inserting it once the
  engine returns; an insertion already sent to the target cannot be recalled.
- **Microphone wake-up:** give a laptop mic array about half a second to wake up
  after pressing the chord before you start speaking.
- **No text appearing?** Open **Settings → Microphone**, pick another input
  device, and press **Test mic**. The level should read *good* while you speak.

After each dictation the Hub shows the raw and final text, and the final text is
saved to History (subject to your retention setting). Text is inserted into the
window that was focused when you started recording. MOZHI blocks insertion into
native Windows password controls, elevated targets (unless MOZHI is elevated
too), and its own windows. Web/Electron password boxes cannot currently be
detected reliably, so avoid dictating into password fields in browsers.

## Privacy

MOZHI is designed to keep your voice and text on your machine.

- **No account, no cloud, no telemetry.** `HF_HUB_DISABLE_TELEMETRY=1` and
  `DO_NOT_TRACK=1` are set at startup.
- **Audio is processed in memory** and is never uploaded. Transcripts are stored
  locally in SQLite.
- **Local data lives under `%LOCALAPPDATA%\MOZHI`:**
  - `models\` — downloaded Whisper model files
  - `data\mozhi.sqlite` — settings, history, and dictionary
  - `logs\mozhi.log` — privacy-safe diagnostics (state changes, timings, input
    levels; never transcript text, clipboard contents, or window titles)
- **Network use is limited to one-time downloads of Whisper models from
  Hugging Face**, triggered by your action (the Silero VAD ONNX asset ships
  inside the `faster-whisper` dependency and is bundled by the frozen build).
  MOZHI makes no LLM or local-model polish requests; nothing is sent to
  Ollama, llama.cpp, LM Studio, or any other text-generation service.
- **Clipboard safety:** empty and plain-text clipboards are saved and restored;
  restore is skipped if another app changes the clipboard during the paste.
  Clipboards holding images, files, HTML, RTF, or other rich formats are left
  untouched and MOZHI types the text instead. Temporary paste clips are marked
  excluded from Windows clipboard history and cloud clipboard sync where
  supported, and clipboard contents are never logged.
- **Model downloads can be deleted at any time** from the Models tab or by
  removing `%LOCALAPPDATA%\MOZHI\models`.

## Tests

```powershell
python tests/test_core.py
```

The suite covers the rules engine, deterministic editor, writing styles,
storage/retention, orchestrator state machine (fakes plus hands-free, Esc/lock
cancellation during processing, and tap guard), hotkey chord logic and callback
ABI, Win32 input struct layout, clipboard safety/round-trip and private
clipboard formats, async diagnostics, self-test checks, single-instance
focus signalling, and elevation checks.

You can also verify an installed or frozen build without touching the
microphone, clipboard, hotkeys, or single-instance mutex:

```powershell
python -m mozhi --self-test
MOZHI.exe --self-test
```

## Tech stack

- Python and PySide6 (UI)
- SoundDevice (audio capture)
- Silero VAD via ONNX Runtime (bundled with Faster-Whisper; voice activity detection)
- Faster-Whisper / CTranslate2 (local speech-to-text)
- SQLite (local history, settings, dictionary)
- Windows clipboard and `SendInput` (text insertion)
- Low-level Windows keyboard hook (`WH_KEYBOARD_LL`) for global shortcuts
- PyInstaller and Inno Setup (Windows bundle and per-user installer)

## Project structure

```text
mozhi/
  mozhi/
    app.py          composition root and model manager
    audio/          microphone capture, resampling, devices, chime
    speech/         Faster-Whisper wrapper and model catalog
    editing/        cleanup rules, writing styles, deterministic formatter
    core/           orchestrator state machine, event bus, state, errors
    hotkeys/        low-level keyboard hook and shortcut presets
    insert/         clipboard/typing insertion, focus and safety guards
    platform/       Win32 bindings, app paths, privacy-safe diagnostics
    storage/        SQLite schema, repositories, retention
    ui/             Hub, onboarding, Flow Bar, tray, theme, icons
  packaging/        PyInstaller entry point, Inno Setup script, build script
  MOZHI.spec        PyInstaller bundle definition
  tests/
    test_core.py    unit and ABI regression tests
```

## Known limitations and roadmap

- No code-signed installer or published prebuilt release yet; an unsigned
  PyInstaller + Inno Setup build path is available in `packaging/`.
- Shortcuts are chosen from four presets; a full custom chord recorder is not
  implemented yet.
- Windows only. The hotkey hook and insertion layer use Win32 APIs.
- Web/Electron password boxes are not reliably detectable; native Windows
  password controls are blocked.
- Editing is deterministic (rules and writing styles); there is no LLM or local
  text-generation polish.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) first. For security issues, follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.

## License

MOZHI source code is released under the [MIT License](LICENSE).
Third-party components retain their own licenses — see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
