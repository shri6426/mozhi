# Security Policy

MOZHI is a local, offline-first dictation app. We take security and privacy
reports seriously, especially anything that could leak audio, transcripts,
clipboard contents, or allow unintended input injection.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |

Only the latest released version receives security fixes.

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Use GitHub's private vulnerability reporting:

1. Open the repository's **Security** tab.
2. Select **Report a vulnerability**.
3. Include a description, impact, reproduction steps, affected version, and any
   suggested fix.

If private reporting is not available, contact a maintainer privately and ask
for a secure channel before sharing exploit details. This is a volunteer
project, so responses are best-effort; we will acknowledge reports as soon as
we can and keep you updated on remediation.

Please avoid including real transcripts, passwords, API keys, or other sensitive
data in reports. Use synthetic examples where possible.

## What to include

- Affected MOZHI version and commit, if known
- Windows version and Python version
- Whether the issue involves audio capture, transcription, editing, insertion,
  hotkeys, storage, or model downloads
- Clear reproduction steps and expected versus actual behavior
- Any privacy or data-exposure impact

## Security and privacy design

- Audio is processed locally and is not uploaded by MOZHI.
- No account, cloud sync, analytics, or telemetry is built in.
- Diagnostic logs are designed not to contain transcript text, clipboard
  contents, or window titles.
- MOZHI has no LLM or local text-generation integration. Editing is
  deterministic and offline, with no Ollama, llama.cpp, LM Studio, or other
  local/remote LLM calls. Legacy `llm_*` settings in an existing database are
  ignored.
- Text insertion checks the foreground window and its focused child control for
  native Windows password controls (via `GetGUIThreadInfo`), skips elevated
  windows when MOZHI is not elevated, and avoids MOZHI's own windows. Web/Electron
  password fields are not reliably detectable and should not be relied on as
  protected.
- `Esc` and Windows desktop-lock/session-end notifications cancel an in-flight
  dictation before insertion where possible. An insertion already sent to the
  target app cannot be recalled.
- Clipboard save/restore only replaces empty or plain-text clipboards; rich and
  non-text clipboard contents are never overwritten. Temporary paste clips and
  automatic no-target copies are always marked excluded from clipboard history
  and cloud clipboard sync where supported, independent of the restore setting.
- History retention is enforced at write time: `never` skips SQLite history
  writes entirely, and deletions use SQLite `secure_delete` plus
  `PRAGMA wal_checkpoint(TRUNCATE)` to flush deleted pages from the WAL.
  Retention is also enforced at startup and immediately when the setting
  changes.
- Whisper models are downloaded on demand over HTTPS from Hugging Face; model
  files are not bundled in the source repository. `is_downloaded()` verifies
  that required files are present and non-empty, but this is a completeness
  check rather than a cryptographic signature check of upstream weights. The
  Silero VAD ONNX asset ships inside the `faster-whisper` dependency and is
  bundled by the frozen build; MOZHI does not download it separately.

## Out of scope

The following are generally out of scope for this policy:

- Attacks that require local administrator or SYSTEM privileges
- Malicious modification of local model files, Python packages, or the user's
  environment
- Vulnerabilities in third-party dependencies that are already fixed upstream
  and do not have a practical impact on MOZHI — please report those upstream
- Social engineering and denial-of-service against third-party model hosts
- Issues that only affect unsupported versions or modified builds

## Disclosure

We will coordinate disclosure with the reporter and credit reporters in the
release notes unless they prefer to remain anonymous. Please give us a
reasonable opportunity to ship a fix before publishing details.
