# AI Chat Exporter

Export public ChatGPT, Codex, Claude, and Gemini share links to plain-text transcripts.

## Features

- **ChatGPT** support — pure Python, no dependencies
- **Codex** support — selected under the ChatGPT option; pure Python, no dependencies
- **Claude** support — Playwright browser capture (uses installed Chrome when available)
- **Gemini** support — public share RPC over HTTP; no browser dependency
- Proper message attribution (USER vs ChatGPT/Codex/Claude/Gemini)
- Auto-detects service from URL
- Interactive menu when run without arguments
- Tkinter desktop interface (Python GUI)
- Native SwiftUI interface (macOS)
- Portable one-file executable (Windows)

## Supported URLs

| Service | URL Format |
|---------|------------|
| ChatGPT | `https://chatgpt.com/share/<uuid>` |
| Codex   | `https://chatgpt.com/s/cx_<id>` |
| Claude  | `https://claude.ai/share/<uuid>` |
| Gemini  | `https://share.gemini.google/<id>` (also `gemini.google.com/share/<id>`) |

## Quick Start

### Desktop app (macOS)
```bash
# Build the native macOS app
./build_macos.command

# Or run directly with Python
python3 app.py
```

### Desktop app (Windows)
```cmd
REM Build the portable Windows exe
build_windows.bat

REM Or run directly with Python
python app.py
```

### Terminal
```bash
# Interactive menu
python3 chatgpt_share_to_txt.py

# Auto-detect service from URL
python3 chatgpt_share_to_txt.py "https://chatgpt.com/share/..."
python3 chatgpt_share_to_txt.py "https://claude.ai/share/..."
python3 chatgpt_share_to_txt.py "https://share.gemini.google/..."

# Choose output file
python3 chatgpt_share_to_txt.py "url" -o output.txt

# Print to stdout
python3 chatgpt_share_to_txt.py "url" --stdout
```

## Building

### macOS (.app)
Run `./build_macos.command`. Requirements:
- Python 3.9+ (for the export engine via PyInstaller)
- Swift compiler (for the SwiftUI interface)
- macOS 13+ target

The script creates `dist/AI Chat Exporter.app` with the SwiftUI interface and bundled Python export engine. No Python needed on the target Mac for ChatGPT/Codex/Gemini.

Set `MACOS_ARCH=arm64` or `MACOS_ARCH=x86_64` to build for a specific architecture.

### Windows (.exe)
Run `build_windows.bat` on a Windows machine. Requirements:
- Python 3.9+

Creates `dist/AI Chat Exporter.exe` — a single portable file. No Python needed on the target PC for ChatGPT/Codex/Gemini.

## Output Format

```
==============================================================================
ChatGPT Conversation Transcript
==============================================================================
Title : My Conversation
Source: https://chatgpt.com/share/...
Turns : 10
==============================================================================

--- [1] USER --------------------------------------------------------
My question...

--- [2] ChatGPT (gpt-5) ---------------------------------------------
Answer...

==============================================================================
End of transcript
==============================================================================
```

## Requirements

- Python 3.9+
- For ChatGPT, Codex, and Gemini: No additional dependencies
- For Claude: Playwright package and a browser (uses installed Chrome when available)
- For the GUI: Tkinter (included with standard Python)

## Claude Pasted Files Limitation

Claude's share links **hide pasted files and content**. This is a deliberate design choice by Claude. To export conversations **with** file content, use Claude → Settings → Export Data.

## License

MIT
