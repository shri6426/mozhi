# Changelog

All notable changes to MOZHI are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Open-source project files: contributing guide, code of conduct, security
  policy, issue and pull-request templates, CI workflow, and Dependabot config.
- Package metadata for MIT licensing, supported Python versions, bundled UI SVG
  assets, and project URLs.
- Top-level crash handler in `main()`: startup failures now show a visible
  error dialog (with traceback) instead of crashing silently.
- Clear "Install from GitHub" instructions in `README.md` (editable checkout
  and `pip install git+https://...`).

### Changed

- Replaced local-machine setup paths and personal example names in the UI and
  documentation with portable, generic examples.
- Added `[project.urls]` to `pyproject.toml`.

### Fixed

- Moved `[project.urls]` to the end of the `[project]` metadata so
  `keywords`, `classifiers`, and `dependencies` remain valid project fields.
  This fixes the CI install step failing on a fresh `pip install -e .`.

## [0.1.0] - 2026-12-24

### Added

- Initial public open-source release of MOZHI, an offline-first,
  privacy-first Windows dictation app.
- Push-to-talk (`Win + Shift` default), hands-free mode, Esc cancel, and
  selectable shortcut presets.
- Local Faster-Whisper transcription with Silero VAD, audio preprocessing,
  hotwords, beam search, and hallucination guard.
- Deterministic transcript cleanup, writing styles, custom vocabulary, and
  automatic replacement rules.
- Hub UI with Dictate, History, Dictionary, Customize, Models, Settings, and
  About pages, plus onboarding, tray controls, themes/accents, and Flow Bar.
- Clipboard/typing insertion with focus capture, clipboard restore, and
  password/elevation guards.
- Optional loopback-only Ollama polish and local SQLite history with retention
  controls.
- MIT License and third-party notices.

### Changed

- Renamed the application from its early working name to MOZHI, with a one-time
  migration of local data and models.
