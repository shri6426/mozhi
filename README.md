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
- **Cancel:** press `Esc` while recording or processing.
- **Writing styles:** `Natural`, `Formal`, `Concise`, `Email`, and `Casual`,
  switchable from the Dictate page, tray menu, or onboarding.
- **Local speech recognition:** Faster-Whisper with beam search, hotwords, a
  hallucination guard, audio normalization, and Silero VAD.
- **Dictionary:** custom vocabulary (hotwords) plus automatic text replacements.
- **History:** searchable local history with raw and final transcript previews
  and configurable retention.
- **Optional local AI polish:** style-aware rewriting through an Ollama server on
  loopback (`127.0.0.1` / `localhost`) only. Off by default.
- **Desktop UI:** sidebar Hub, animated floating Flow Bar with live waveform,
  themes and accents, and onboarding.
- **Careful insertion:** clipboard paste with save/restore, Unicode typing
  fallback, and guards for password fields, elevated windows, and MOZHI's own
  windows.

## Requirements

- Windows 10 or 11
- Python 3.10+ (developed and tested on Python 3.14)
- A working microphone
- Internet access for the one-time model download; fully offline after that
- Optional: [Ollama](https://ollama.com/) running locally for LLM polish

## Install and run

### From a GitHub checkout (recommended for development)

```powershell
git clone https://github.com/<your-username>/mozhi.git
cd mozhi
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m mozhi
```

### Install directly from GitHub (no checkout)

```powershell
python -m pip install git+https://github.com/<your-username>/mozhi.git
python -m mozhi
```

The first launch walks through microphone setup and downloads the Whisper
`base.en` model (~140 MB) into `%LOCALAPPDATA%\MOZHI\models`. You can also
download or switch models later from the **Models** tab.

> **Source-only for now.** MOZHI ships as Python source; there is no signed
> `.exe` installer or prebuilt release yet. `pip install -e .` (editable) is
> best for development/contributing; `pip install git+...` installs a regular
> copy. Both need network access the first time to fetch dependencies and build
> tooling. After that, dictation runs fully offline.
>
> Replace `<your-username>` with the actual repository owner. If you are the
> maintainer, point these at your published repo before sharing.

## How to dictate

- **Push-to-talk:** hold your shortcut, wait for **Listening…**, speak, then
  release. A quick tap shorter than 250 ms is ignored.
- **Hands-free:** press the hands-free chord (`Win + Shift + Space` by default)
  to start; press it again to stop. A quick double-tap within 450 ms cancels.
- **Microphone wake-up:** give a laptop mic array about half a second to wake up
  after pressing the chord before you start speaking.
- **No text appearing?** Open **Settings → Microphone**, pick another input
  device, and press **Test mic**. The level should read *good* while you speak.

After each dictation the Hub shows the raw and final text, and the final text is
saved to History (subject to your retention setting). Text is inserted into the
window that was focused when you started recording. MOZHI never pastes into
password fields, elevated targets (unless MOZHI is elevated too), or its own
windows.

## Privacy

MOZHI is designed to keep your voice and text on your machine.

- **No account, no cloud, no telemetry.** `HF_HUB_DISABLE_TELEMETRY=1` and
  `DO_NOT_TRACK=1` are set at startup.
- **Audio is processed in memory** and is never uploaded. Transcripts are stored
  locally in SQLite.
- **Local data lives under `%LOCALAPPDATA%\MOZHI`:**
  - `models\` — downloaded Whisper and Silero VAD model files
  - `data\mozhi.sqlite` — settings, history, and dictionary
  - `logs\mozhi.log` — privacy-safe diagnostics (state changes, timings, input
    levels; never transcript text, clipboard contents, or window titles)
- **Network use is limited to:**
  - one-time downloads of Whisper models from Hugging Face and the Silero VAD
    model from GitHub, triggered by your action;
  - requests to an Ollama server on loopback only, when you enable LLM polish.
- **Clipboard safety:** pasted text is restored afterwards where possible, and
  clipboard contents are never logged.
- **Model downloads can be deleted at any time** from the Models tab or by
  removing `%LOCALAPPDATA%\MOZHI\models`.

## Tests

```powershell
python tests/test_core.py
```

The suite covers the rules engine, editor fallbacks, writing styles,
storage/retention, orchestrator state machine (fakes plus hands-free, Esc, and
tap guard), hotkey chord logic and callback ABI, Win32 input struct layout,
clipboard round-trip, and elevation checks.

## Tech stack

- Python and PySide6 (UI)
- SoundDevice (audio capture)
- Silero VAD via ONNX Runtime (voice activity detection)
- Faster-Whisper / CTranslate2 (local speech-to-text)
- SQLite (local history, settings, dictionary)
- Windows clipboard and `SendInput` (text insertion)
- Low-level Windows keyboard hook (`WH_KEYBOARD_LL`) for global shortcuts

## Project structure

```text
mozhi/
  mozhi/
    app.py          composition root and model manager
    audio/          microphone capture, resampling, devices, chime
    speech/         Faster-Whisper wrapper, model catalog, VAD
    editing/        cleanup rules, writing styles, formatter, Ollama client
    core/           orchestrator state machine, event bus, state, errors
    hotkeys/        low-level keyboard hook and shortcut presets
    insert/         clipboard/typing insertion, focus and safety guards
    platform/       Win32 bindings, app paths, privacy-safe diagnostics
    storage/        SQLite schema, repositories, retention
    ui/             Hub, onboarding, Flow Bar, tray, theme, icons
  tests/
    test_core.py    unit and ABI regression tests
```

## Known limitations and roadmap

- No signed Windows installer yet; run from source with Python for now.
- Shortcuts are chosen from four presets; a full custom chord recorder is not
  implemented yet.
- Windows only. The hotkey hook and insertion layer use Win32 APIs.
- LLM polish requires a separate local Ollama installation.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) first. For security issues, follow
[SECURITY.md](SECURITY.md) instead of opening a public issue.

## License

MOZHI source code is released under the [MIT License](LICENSE).
Third-party components retain their own licenses — see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
