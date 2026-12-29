# MOZHI FAQ

## Basics

### What is MOZHI?

MOZHI is a free, open-source, offline-first voice dictation app for Windows. Hold a shortcut,
speak, release, and cleaned-up text is inserted into the app you are already using. See the
[README](../README.md) for features and screenshots.

### Is MOZHI really free?

Yes. MOZHI is MIT-licensed. There is no paid tier, account, trial, or telemetry.

### Which Windows versions are supported?

Windows 10 and 11 on x64. The hotkey hook, clipboard insertion, and session-lock watcher use
Win32 APIs, so MOZHI is Windows-only today.

### Does MOZHI need an internet connection?

Only for the one-time Whisper model download (from Hugging Face). After the model is on disk,
dictation, editing, history, and insertion work fully offline.

### Does MOZHI use AI or an LLM to rewrite my text?

Speech recognition uses a local Whisper model (Faster-Whisper/CTranslate2), which is a neural
speech-to-text model. Text cleanup and writing styles do **not** use an LLM, Ollama, llama.cpp,
LM Studio, or any remote prompt service — they are deterministic rules. MOZHI deliberately does
not do free-form rewriting.

### Is there a signed installer or published binary release?

Not yet. You can run from source or build an unsigned portable zip and per-user installer with
`packaging/build_windows.ps1`. Because builds are unsigned, Windows SmartScreen may warn until a
code-signing certificate is configured. See [RELEASING.md](RELEASING.md).

## Setup and models

### Which model should I use?

For English, `parakeet-tdt-0.6b-v2` (~661 MB, about 1 GB of memory) is the most accurate.
`base.en` (~142 MB) is the default and is fine for clear everyday dictation. `small.en`
(~464 MB) is the recommended upgrade for accents, casual speech, and technical vocabulary. The
multilingual models (`tiny`, `base`, `small`, `medium`, `large-v3-turbo`) can transcribe other
languages; deterministic style rules are English-tuned.

### Where are models stored?

`%LOCALAPPDATA%\MOZHI\models`, in the Hugging Face cache layout used by Faster-Whisper. Delete a
model by removing its folder there.

### How do I switch models?

Open **Models**, download the model you want, then press **Use**. Switching is refused while a
dictation is in progress; finish or cancel it first. If a download completes while a dictation is
running, MOZHI marks the model downloaded but waits for you to press **Use** again.

### Can I use my GPU?

The device preference can be set to `auto`, `cpu`, or `cuda` in Settings. CPU `int8` works
everywhere; CUDA requires a compatible NVIDIA setup and CTranslate2 CUDA libraries available to
the process. `auto` falls back to CPU when CUDA is unavailable.

### Why does the first launch take a moment?

The model has to download once, and the first transcription loads the model weights into memory.
Warm-up happens in the background on the model worker.

### I use my own fine-tuned Whisper model. Can I import it?

Custom model import is not implemented in 0.2.0. The Models page lists the curated Faster-Whisper
catalogue.

## Dictation and hotkeys

### How do I dictate?

Hold `Win + Shift`, wait for **Listening…**, speak, and release. For longer thoughts, press
`Win + Shift + Space` to start hands-free and press it again to stop. Press `Esc` to cancel while
recording or processing.

### The shortcut conflicts with another app.

Open **Settings** and choose another preset (`Win + Shift`, `Ctrl + Win`, `Ctrl + Alt`, or
`Alt + Shift`). The hands-free chord for each preset adds `Space`. Full custom chord recording is
not implemented yet.

### I changed shortcuts while dictating and nothing happened.

Shortcut changes made during an active hold or hands-free session are deferred until the session
returns to idle, so the key-up that ends your dictation is never dropped. The new shortcut applies
moments after the session finishes.

### My quick tap did not start dictation.

Taps shorter than 250 ms are treated as accidental and ignored. Hold for a moment before speaking.
Laptop microphone arrays may also need about half a second to wake up.

### Nothing was pasted. Where did my text go?

The Hub still shows the result. Common reasons:

- **No focused text field** (`NO_TARGET`) — with auto-copy enabled, the text was copied privately
  to the clipboard. Click a field and press **Re-insert** or paste manually.
- **Password field** (`SECURE_FIELD`) — native Windows password controls are blocked by design.
- **Elevated window** (`ELEVATED_TARGET`) — MOZHI does not insert into admin windows unless MOZHI
  itself is running elevated.
- **Focus was on MOZHI** — MOZHI tries to return to the window that was focused when dictation
  started; if it cannot, it copies instead of typing into itself.
- **No speech detected** (`NO_SPEECH`) — nothing was transcribed.
- **Cancel / desktop lock** — the session was discarded before insertion.

### Can I dictate into browser password boxes or Electron apps?

Native Windows password controls are detected and blocked. Browser and Electron password inputs
are not reliably detectable as passwords, so MOZHI cannot promise protection there. Avoid
dictating secrets or passwords into browsers. Browser address bars, textareas, and ordinary text
inputs work with the standard paste/typing path.

### Can I undo an insertion?

MOZHI does not inject undo commands. Use the target app's own **Undo** (`Ctrl + Z`) right after
insertion. Once text has been sent to the target, MOZHI cannot recall it; `Esc` only cancels before
insertion.

### Will locking my PC cancel dictation?

Yes. MOZHI registers for Windows session notifications; locking the desktop or ending the session
cancels an in-flight dictation so text is not pasted into whatever gains focus afterwards.

## Privacy and clipboard

### Does my audio ever leave my PC?

No. Audio is buffered in memory, transcribed locally, and discarded. MOZHI never writes audio
files or uploads them.

### What data is stored locally?

Under `%LOCALAPPDATA%\MOZHI`: `models\` (Whisper weights), `data\mozhi.sqlite` (settings, history,
dictionary, snippets), and `logs\mozhi.log` (privacy-safe diagnostics). See
[PRIVACY.md](PRIVACY.md).

### Does “Never” retention really avoid writing transcripts?

Yes. With retention set to `never`, MOZHI skips the history insert entirely and purges existing
rows immediately and at startup. Deletions use SQLite `secure_delete` and truncate the WAL. See
the honest limits about backups and SSD wear-levelling in [PRIVACY.md](PRIVACY.md).

### Why was my rich clipboard left alone?

MOZHI only snapshots and restores empty or plain-text clipboards. If your clipboard holds an
image, files, HTML, or RTF, MOZHI leaves it untouched and types the transcript instead when typing
fallback is enabled. It will not erase a copied screenshot just to paste text.

### Will my dictated text show up in Windows clipboard history?

MOZHI marks temporary paste clips and automatic no-target copies with Windows registered formats
that exclude them from clipboard history and cloud clipboard sync where supported. Explicit
**Copy** buttons do a normal copy.

### What do the logs contain?

Operational details such as model name, backend, timings, state changes, capture levels, and
error codes. They never contain transcript text, clipboard contents, window titles, or raw audio.

## Troubleshooting

### The mic level does not move in Settings.

Pick a different input device under **Settings → Microphone** and press **Test**. Check
Windows **Privacy & security → Microphone** access for desktop apps. USB headsets sometimes
expose multiple inputs; try each.

### No text appears and the log shows `ASR_ERROR`.

Try a shorter clip or a smaller model (`tiny.en` or `base.en`). Make sure the model finished
downloading and is shown as installed/active in **Models**.

### The app will not start a second time.

MOZHI is single-instance. Launching it again signals the first instance to show/raise its Hub or
onboarding window and exits quietly.

### Where can I report a bug or ask for help?

Use the GitHub issue templates. For security or privacy problems, report privately following
[SECURITY.md](../SECURITY.md) — do not open a public issue with exploit details or sensitive data.

### How can I contribute?

See [CONTRIBUTING.md](../CONTRIBUTING.md) and [ARCHITECTURE.md](ARCHITECTURE.md). Bug reports,
docs, tests, UI polish, and focused features are welcome.
