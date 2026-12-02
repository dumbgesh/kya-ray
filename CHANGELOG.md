# Changelog

All notable changes to the Kya-Ray desktop application are documented in this file.

---

## [1.0.0-beta.5] - 2026-12-02

### What's new
- **UI redesign & refreshed branding**: Rebuilt the assistant window as a single translucent-white rounded card (`806 × 438` reference proportions) with a subtle blue-tinted border and outer glow, official transparent `K/R` symbol and `Kya-Ray` wordmark header assets, inset dividers, a bottom-left golden-yellow accent mark, and a refreshed `Copy` action button.
- **New application icon**: Generated a multi-resolution Windows `.ico` (`16`–`256` px) and `.png` from the official `K/R` brand symbol and configured `QApplication` window icon and Windows `AppUserModelID`.
- **Customizable global keyboard shortcuts (#12)**: Users can now customize the global activation shortcut (default: `Ctrl + Alt + Space`) via right-click $\to$ *Shortcut Settings...* on the assistant window, record a new modifier + key combination, apply it at runtime without restarting, or restore the default shortcut.
- **Native Windows shortcut registration**: Replaced the passive `pynput` activation hook with Windows `RegisterHotKey` integrated into the PySide6 event loop (`QAbstractNativeEventFilter`), providing OS-level conflict detection (`ERROR_HOTKEY_ALREADY_REGISTERED` / `1409`), `MOD_NOREPEAT` repeat suppression, and atomic runtime rebinding with rollback on failure.
- **Persistent user preferences**: Saved atomically in `%LOCALAPPDATA%\Kya-Ray\preferences.json` with schema validation and automatic fallback to `Ctrl + Alt + Space` if missing or corrupted.

### Improvements
- Improved dynamic height sizing and variable-length response scrolling with `15px` `Segoe UI` typography and clean scrollbar styling.
- Added an on-demand `Escape` dismissal listener active only while the assistant window is visible, preserving global `Escape` dismissal without retaining a permanent low-level keyboard hook.
- Updated clipboard selection capture to safely release Windows (`cmd`) modifier keys alongside `Ctrl`, `Alt`, and `Shift` before simulating `Ctrl + C`.

### Notes
- This is a beta release. You may encounter bugs.
- A free Groq API key is required for AI features.

---

## [1.0.0-beta.4] - 2026-11-24

### What's new
- **Transactional update validation**: Added a dedicated `VALIDATING` transaction state ensuring the newly installed application completes startup handshake validation before transaction commitment.
- **Fail-safe update recovery**: Protected transaction recovery against race conditions during post-update handshake validation.
- **PID reuse and directory lock protection**: Added 64-bit Windows process start-time verification to guard against PID reuse, and prevented in-place rollback while executing within the installation directory.

### Improvements
- Resolved release-blocking post-update startup failure ("no Qt platform plugin could be initialized").
- Hardened backup lifecycle to guarantee known-good rollback files are preserved until validation succeeds.
- Added comprehensive unit and end-to-end regression suites for installer process lifecycle.

### Notes
- This is a beta release. You may encounter bugs.
- A free Groq API key is required for AI features.

---

## [1.0.0-beta.3] - 2026-11-20

### What's new
- **Enhanced creative generation**: Greatly improved response variety for creative requests (e.g., jokes, stories, poems, and creative lines) to prevent repetitive or formulaic outputs.
- **Intent-aware sampling temperature**: Tuned AI sampling parameters specifically for creative drafting (temperature 0.7) while maintaining precision and factual accuracy for code, summaries, and explanations (temperature 0.2).
- **Original & context-aware writing**: Upgraded prompt guidelines to avoid clichés, stock templates, and predictable one-liners in favor of fresh, natural phrasing.

### Improvements
- Resolved repetitive output issue on creative prompts (#13).
- Added comprehensive unit testing for intent-aware model temperature resolution and prompt variety.
- Improved cross-environment path resolution in test infrastructure.

### Notes
- This is a beta release. You may encounter bugs.
- A free Groq API key is required for AI features.

---

## [1.0.0-beta.2] - 2026-11-11

### What's new
- **In-app update checks**: Kya-Ray can now check for updates from inside the app.
- **Visual download progress**: Updates download with live progress tracking and integrity validation before installation.
- **Safer installation process**: The updater installs updates safely in the background, with automatic backup and recovery if something goes wrong.
- **Background update checks**: Update checks can now run periodically in the background so you know when a new version is ready.

### Improvements
- Improved the Windows update and installation experience.
- Added clearer update progress reporting and error handling.
- Enhanced application startup safety and recovery after an interrupted update.

### Notes
- This is a beta release. You may encounter bugs.
- A free Groq API key is required for AI features.

---

## [1.0.0-beta.1] - 2026-11-03

### What's new
- **Setup window**: Added a setup window to easily configure and test your Groq API key on first launch.
- **Secure credential storage**: Stored API keys securely in Windows Credential Manager without keeping plaintext secrets in local files.
- **Fast streaming responses**: Streaming AI responses connected to GroqCloud for low-latency answers.
- **Clipboard preservation**: Original clipboard content is preserved whenever text is captured.

### Improvements
- Packaged as a standalone Windows application with installer and portable launch scripts.
- Clean application shutdown ensuring both desktop interface and local background service stop together.

---

## [0.2.0-beta] - 2026-11-03

- Initial standalone Windows packaging.
- Added installer and launcher scripts.
- Switched AI inference backend to GroqCloud.

---

## [0.1.0-beta] - 2026-10-29

- Initial prototype release.
