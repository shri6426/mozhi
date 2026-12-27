# MOZHI Privacy Guide

MOZHI is built around one rule: **your voice and text belong on your machine**.

No account. No cloud sync. No analytics. No telemetry SDK. No LLM or remote prompt service.
This document explains exactly what MOZHI processes, where data lives, what leaves your PC (very
little, and only when you ask), and what protections are — and are not — guaranteed.

## What leaves your PC

| Data | Leaves your PC? | Details |
|---|---|---|
| Microphone audio | **No** | Captured into memory, transcribed locally, then discarded. Never written to disk by MOZHI and never uploaded. |
| Transcripts and history | **No** | Stored only in local SQLite under `%LOCALAPPDATA%\MOZHI\data`, subject to your retention setting. |
| Diagnostics | **No** | Written only to `%LOCALAPPDATA%\MOZHI\logs\mozhi.log`. Never uploaded. |
| Clipboard contents | **No** | Read only for plain-text save/restore and never logged or uploaded. |
| Model downloads | **Yes — only when you choose or use a model** | Over HTTPS from Hugging Face. Only the model files are exchanged; your audio and transcripts are never sent. |

MOZHI sets `HF_HUB_DISABLE_TELEMETRY=1`, `DO_NOT_TRACK=1`, and
`HF_HUB_DISABLE_SYMLINKS_WARNING=1` at startup. It has no crash reporter, update pinger, or
usage counter.

The network stack exists solely so Faster-Whisper can download Whisper model files on demand.
The Silero VAD ONNX asset (`silero_vad_v6.onnx`) ships inside the installed `faster-whisper`
package and is included in the frozen Windows bundle; MOZHI does not download it separately.

## Dictation data flow

1. **Trigger** — you press a shortcut, the hands-free chord, the Voice Orb, or the tray toggle.
2. **Capture** — microphone audio is buffered in RAM only (`sounddevice`/PortAudio).
3. **Local transcription** — Faster-Whisper (CTranslate2, CPU `int8` by default) transcribes with
   its bundled Silero VAD. Quiet or very short speech may trigger a second, more sensitive pass.
4. **Deterministic editing** — cleanup rules, spoken punctuation, writing styles, your
   dictionary, and automatic replacements transform the text. No model, network, or LLM is
   involved in this step.
5. **Insertion** — MOZHI pastes via the clipboard with careful save/restore, or types Unicode
   directly when the clipboard is rich or paste is unavailable.
6. **Result and optional history** — the Hub shows the result in memory. The final text is stored in
   local SQLite only according to your retention policy.

Cancelling with `Esc`, locking Windows, or ending the session discards an in-flight result before
insertion where possible. An insertion that has already been sent to the target app cannot be
recalled.

## Local data and retention

Everything MOZHI stores lives under `%LOCALAPPDATA%\MOZHI`:

| Path | Contents |
|---|---|
| `models\` | Hugging Face cache of downloaded Whisper models |
| `data\mozhi.sqlite` | Settings, dictionary, snippets, and dictation history |
| `logs\mozhi.log` | Privacy-safe diagnostics (state transitions, timings, input levels, model/style names) |

Retention is controlled in **Settings → History retention**:

| Mode | Behavior |
|---|---|
| `store` | Dictations are saved locally until you delete them. |
| `24h` | New dictations are saved, then rows older than 24 hours are deleted. Expired rows are also removed at startup and when you switch to this mode. |
| `never` | New transcripts are **never written** to SQLite — not even briefly. Existing history is purged immediately when you choose this mode, at startup, and after dictations. |

When history is deleted (individually, **Clear all**, `24h` expiry, or `never`), MOZHI uses
SQLite `secure_delete` to overwrite freed pages in the main database and runs
`PRAGMA wal_checkpoint(TRUNCATE)` to flush and truncate the write-ahead log so deleted text does
not linger in `-wal` pages. **Clear all** is disabled when history is already empty.

> **Honest limits:** SQLite secure delete and WAL truncation reduce recoverable copies inside
> MOZHI's database files. They cannot control operating-system snapshots, backups, filesystem
> journals, SSD wear-levelling, or forensic copies of the disk. If a transcript must never be
> persisted, use `never` retention and avoid dictating secrets. The clipboard still holds the
> temporary text briefly during paste unless you disable clipboard restore — see below.

Logs intentionally exclude transcript text, raw or final; clipboard contents; and window titles.
Do not attach your SQLite database or full logs to public issues without reviewing them first.

### Deleting everything

1. Quit MOZHI.
2. Delete `%LOCALAPPDATA%\MOZHI` to remove models, history, settings, dictionary, and logs.
3. If you installed the Windows installer build, uninstall **MOZHI** from **Installed apps**
   (or `%LOCALAPPDATA%\Programs\MOZHI`); uninstall preserves `%LOCALAPPDATA%\MOZHI` by design, so
   remove it separately if desired.

## Clipboard policy

MOZHI takes clipboard privacy seriously because dictation touches whatever you last copied.

- **Only empty or plain-text clipboards are snapshotted and restored.** If the clipboard holds
  images, files, HTML, RTF, or other rich formats, MOZHI leaves it completely untouched and types
  the text directly when typing fallback is enabled. With typing fallback disabled, MOZHI refuses
  to modify the clipboard and reports `CLIPBOARD_UNSAFE`.
- **Restore is conditional.** If another app changes the clipboard while MOZHI is pasting, the
  newer content is left alone instead of being overwritten.
- **Temporary paste clips are always private.** Whether or not clipboard restore is enabled,
  clips MOZHI puts on the clipboard are marked with Windows registered formats
  (`CanIncludeInClipboardHistory`, `CanUploadToCloudClipboard`,
  `ExcludeClipboardContentFromMonitorProcessing`) so Windows clipboard history and cloud clipboard
  sync skip them where supported.
- **Automatic copies are private too.** When there is no target field and MOZHI automatically
  copies the transcript for you, that copy is marked private as well. Explicit **Copy** buttons
  perform a normal user-requested copy.
- **Clipboard contents are never logged.**
- **Rich clipboards are never modified** by MOZHI's save/restore path.

With **Restore previous clipboard** turned off, the transcript remains on the clipboard after
pasting (still marked private on a best-effort basis). Turn restore on if you want your original
plain-text clipboard put back.

## Insertion safety guards

MOZHI avoids typing sensitive text into places it should not:

| Guard | Behavior |
|---|---|
| Native Windows password controls | Blocked (`SECURE_FIELD`). MOZHI checks both the foreground window and the focused child control reported by `GetGUIThreadInfo`, so password `Edit` controls inside dialogs are caught. No automatic clipboard copy is made for blocked secure fields. |
| Elevated windows | Blocked (`ELEVATED_TARGET`) when MOZHI is not running elevated. MOZHI never tries to bypass UIPI or elevate itself. |
| MOZHI's own windows | MOZHI tries to hand focus back to the last external window captured when dictation began; if none exists, it does not paste into itself. |
| No focused target | Insertion is skipped (`NO_TARGET`); with **Auto-copy when no target** enabled, the transcript is copied privately and shown in the Hub. |
| Web / Electron password boxes | **Not reliably detectable.** Browser and Electron password inputs are not native Win32 `ES_PASSWORD` controls. MOZHI makes no protection claim for them — avoid dictating into password fields in browsers. |

## Model downloads

- Whisper models are downloaded from Hugging Face over HTTPS on demand, triggered by onboarding,
  the **Models** page, or switching models. No account or token is required by MOZHI.
- Model files are not bundled in the source repository and are not code-signed by MOZHI.
- MOZHI verifies that a snapshot contains the required files (`model.bin`, `config.json`,
  `tokenizer.json`, and a vocabulary file) before treating it as installed; this is a completeness
  check, not a cryptographic signature check of upstream weights.
- Delete models at any time from **Models → Delete** or by removing
  `%LOCALAPPDATA%\MOZHI\models`.

## Diagnostics and logs

`%LOCALAPPDATA%\MOZHI\logs\mozhi.log` records operational events such as startup configuration
(model name, backend, beam size, style, shortcut preset, theme, microphone index, admin status,
retention mode), state transitions, timings, capture levels, and error codes. It is written on a
dedicated daemon thread so the keyboard hook never blocks on disk I/O.

It does **not** record transcript text, clipboard text, window titles, or raw audio.

## Security reporting

Please report suspected privacy or security issues privately — see [SECURITY.md](../SECURITY.md).
Do not include real transcripts, passwords, API keys, or other sensitive data in reports; use
synthetic examples.
