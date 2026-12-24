# Contributing to MOZHI

Thanks for your interest in improving MOZHI. This project is an offline-first,
privacy-first Windows dictation app, and contributions of all sizes are welcome:
bug reports, documentation fixes, tests, UI polish, and focused features.

## Ground rules

1. **Be respectful.** Read and follow the [Code of Conduct](CODE_OF_CONDUCT.md).
2. **Keep it clean-room.** Do not copy code, assets, branding, prompts, or other
   protected material from proprietary dictation products or other projects
   unless the material is clearly licensed for reuse and properly attributed.
3. **Protect privacy.** Do not add telemetry, analytics, accounts, or cloud
   dependencies. Audio must never leave the machine, diagnostic logs must never
   include transcript text, clipboard contents, or window titles, and editing
   must stay deterministic and offline with no LLM/text-generation integration.
4. **No secrets or personal data.** Never commit API keys, tokens, personal
   paths, email addresses, names from your own dictionary, logs, databases,
   models, or audio recordings.

## Development setup

Requirements: Windows 10/11 and Python 3.10+ (tested on Python 3.14).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m mozhi
```

The first run downloads the Whisper model into `%LOCALAPPDATA%\MOZHI\models`.
Tests do not require a microphone, model download, or network access.

## Running tests

```powershell
python tests/test_core.py
```

You can also run the test functions with pytest:

```powershell
pytest tests/test_core.py
```

Please add or update a test in `tests/test_core.py` whenever you fix a bug or
change behavior in the rules engine, state machine, hotkeys, insertion logic,
storage layer, CLI/packaging helpers, or diagnostics.

To check a local frozen build or Windows installer, see the build section in
`README.md` and run `MOZHI.exe --self-test`.

## Where things live

| Area | Path |
|---|---|
| Composition root, model manager | `mozhi/app.py` |
| Orchestrator state machine, events, errors | `mozhi/core/` |
| Microphone capture and devices | `mozhi/audio/` |
| Whisper wrapper and model catalog (Silero VAD comes bundled with faster-whisper) | `mozhi/speech/` |
| Cleanup rules, writing styles, deterministic formatter | `mozhi/editing/` |
| Global hotkey hook and presets | `mozhi/hotkeys/` |
| Clipboard/typing insertion | `mozhi/insert/` |
| Win32 bindings, paths, diagnostics | `mozhi/platform/` |
| SQLite schema, repositories, retention | `mozhi/storage/` |
| Hub, onboarding, Flow Bar, tray, theme | `mozhi/ui/` |
| PyInstaller/Inno Setup packaging and release build script | `packaging/` |
| Tests | `tests/test_core.py` |

## Coding guidelines

- Match the existing style: `from __future__ import annotations`, type hints on
  public functions, dataclasses for config/state, and clear module docstrings.
- Keep the low-level keyboard hook callback fast and non-blocking. Pipeline and
  UI work belongs on the pipeline worker or Qt main thread.
- Never log transcript text, clipboard contents, window titles, or raw audio.
- Preserve the raw transcript; cleanup and style transformations must be
  deterministic and toggleable where practical.
- Do not add Ollama, LLM, or local text-generation integrations; editing must
  remain deterministic and offline.
- Avoid adding dependencies unless they are necessary, maintained, and
  license-compatible with MIT distribution. Update `THIRD_PARTY_NOTICES.md`
  when adding a dependency or bundled asset.
- Keep UI text neutral and free of personal information.

## Submitting a pull request

1. Open an issue first for large or behavior-changing work so the approach can
   be discussed.
2. Keep pull requests focused; separate refactors from behavior changes when
   possible.
3. Update `README.md` and `CHANGELOG.md` when user-facing behavior or setup
   changes.
4. Confirm `python tests/test_core.py` passes and describe any manual testing
   (especially for hotkeys, microphone capture, or text insertion).
5. Complete the pull-request checklist.

## Reporting bugs and requesting features

Use the GitHub issue templates. For bug reports, include your Windows version,
Python version, MOZHI version, microphone/model details, and relevant
privacy-safe lines from `%LOCALAPPDATA%\MOZHI\logs\mozhi.log`. Remove any
personal information before posting.

**Do not report security vulnerabilities in public issues.** See
[SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE), the same license as the rest of the project. No
contributor license agreement is required.
