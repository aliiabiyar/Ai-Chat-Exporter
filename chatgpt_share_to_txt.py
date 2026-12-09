#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Chat Exporter
================

Export public ChatGPT, Codex, Claude, or Gemini share links to plain-text transcripts.

Supports:
  - ChatGPT: https://chatgpt.com/share/<id>
  - Codex:   https://chatgpt.com/s/cx_<id>
  - Claude:  https://claude.ai/share/<id>
  - Gemini: https://share.gemini.google/<id>

Usage
-----
  python3 chatgpt_share_to_txt.py                     # interactive menu
  python3 chatgpt_share_to_txt.py <share-url>         # auto-detect service
  python3 chatgpt_share_to_txt.py <url> -o out.txt    # choose output file
  python3 chatgpt_share_to_txt.py <url> --json raw.json  # also dump raw JSON

Dependencies
------------
  - ChatGPT: Pure Python 3 (no dependencies)
  - Codex:   Pure Python 3 (no dependencies)
  - Claude: Playwright with installed Chrome when available
  - Gemini: Pure Python 3 (no dependencies)
"""

from __future__ import annotations

import argparse
import base64
import html as html_mod
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

if sys.getrecursionlimit() < 10000:
    sys.setrecursionlimit(10000)
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.error import HTTPError, URLError

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

DEAD_SHARE_MARKERS = (
    "Can't load shared conversation",
    "Cant load shared conversation",
    "conversation doesn't exist",
    "conversation does not exist",
    "conversation is no longer available",
)

VISIBLE_ROLES = frozenset({"user", "assistant"})

# Codex share ids look like cx_<32 hex chars> and are published at
# https://chatgpt.com/s/cx_<id>; their data comes from a public JSON endpoint.
CODEX_ID_RE = re.compile(r"cx_[0-9a-f]{16,}", re.I)

# ---------------------------------------------------------------------------
# Service detection
# ---------------------------------------------------------------------------

def detect_service(url: str) -> str:
    """Detect the service for a share URL. Codex is grouped under ChatGPT."""
    url_lower = (url or "").lower()
    if "chatgpt.com/s/cx_" in url_lower or CODEX_ID_RE.fullmatch(url_lower.strip()):
        return "codex"
    if "chatgpt.com/share/" in url_lower or "chat.chatgpt.com/share/" in url_lower:
        return "chatgpt"
    if "claude.ai/share/" in url_lower:
        return "claude"
    if any(host in url_lower for host in ("share.gemini.google/", "gemini.google.com/share/", "g.co/gemini/share/")):
        return "gemini"
    return "unknown"


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------

SHARE_ID_RE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)


def normalize_chatgpt_url(raw: str) -> str:
    """Accept a bare id, a full URL, or a URL with extra junk, and return the
    canonical https://chatgpt.com/share/<id> URL."""
    raw = (raw or "").strip().strip('"').strip("'")
    m = SHARE_ID_RE.search(raw)
    if not m:
        raise ValueError(
            "Could not find a share id in that input.\n"
            "Expected something like https://chatgpt.com/share/<uuid>"
        )
    return "https://chatgpt.com/share/" + m.group(1).lower()


def normalize_claude_url(raw: str) -> str:
    """Accept a bare id, a full URL, or a URL with extra junk, and return the
    canonical https://claude.ai/share/<id> URL."""
    raw = (raw or "").strip().strip('"').strip("'")
    m = SHARE_ID_RE.search(raw)
    if not m:
        raise ValueError(
            "Could not find a share id in that input.\n"
            "Expected something like https://claude.ai/share/<uuid>"
        )
    return "https://claude.ai/share/" + m.group(1).lower()


def normalize_codex_url(raw: str) -> str:
    """Accept a bare Codex id, a full URL, or a URL with extra junk, and return
    the canonical https://chatgpt.com/s/cx_<id> URL."""
    raw = (raw or "").strip().strip('"').strip("'")
    m = CODEX_ID_RE.search(raw)
    if not m:
        raise ValueError(
            "Could not find a Codex share id in that input.\n"
            "Expected something like https://chatgpt.com/s/cx_<id>"
        )
    return "https://chatgpt.com/s/" + m.group(0).lower()


def normalize_gemini_url(raw: str) -> str:
    """Resolve Gemini's short share URL and return its canonical public link."""
    raw = (raw or "").strip().strip('"').strip("'")
    raw = re.sub(r"^\[?(https?://[^\])]+)\]\([^)]*\)$", r"\1", raw)
    match = re.search(r"(?:share\.gemini\.google/|gemini\.google\.com/share/|g\.co/gemini/share/)([A-Za-z0-9_-]+)", raw, re.I)
    if not match:
        raise ValueError("Expected a Gemini share link such as https://share.gemini.google/<id>")
    url = raw if raw.lower().startswith("http") else "https://share.gemini.google/" + match.group(1)
    if "gemini.google.com/share/" in url.lower():
        return "https://gemini.google.com/share/" + match.group(1)
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            final_url = response.geturl()
            short_page = response.read(512_000).decode("utf-8", errors="replace")
    except (HTTPError, URLError):
        # The short id is also accepted by Gemini's public RPC.
        return "https://share.gemini.google/" + match.group(1)
    canonical = re.search(r"gemini\.google\.com/share/([A-Za-z0-9_-]+)", final_url + "\n" + short_page, re.I)
    return "https://gemini.google.com/share/" + canonical.group(1) if canonical else "https://share.gemini.google/" + match.group(1)


# ---------------------------------------------------------------------------
# Fetching (ChatGPT - pure HTTP)
# ---------------------------------------------------------------------------

def _curl_get_text(url: str, accept: str, timeout: float = 30.0) -> Optional[str]:
    curl_bin = shutil.which("curl")
    if not curl_bin:
        return None
    popen_kwargs: dict = {"capture_output": True}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            [
                curl_bin, "-sSLf", "--compressed",
                "--max-time", str(int(timeout)),
                "-A", DEFAULT_UA,
                "-H", f"Accept: {accept}",
                "-H", "Accept-Language: en-US,en;q=0.9",
                url,
            ],
            **popen_kwargs,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout.decode("utf-8", errors="replace")
    except Exception:
        pass
    return None


def fetch_chatgpt_share_api(share_url: str, timeout: float = 30.0) -> Optional[dict]:
    """Fetch ChatGPT conversation JSON directly from /backend-api/share/<id>."""
    m = re.search(r"/share/([0-9a-fA-F-]+)", share_url)
    if not m:
        return None
    api_url = f"https://chatgpt.com/backend-api/share/{m.group(1)}"
    raw_text: Optional[str] = None
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_text = resp.read().decode("utf-8", errors="replace")
    except Exception:
        raw_text = _curl_get_text(api_url, "application/json", timeout=timeout)

    if not raw_text:
        return None
    try:
        data = json.loads(raw_text)
        if isinstance(data, dict) and (data.get("linear_conversation") or data.get("mapping")):
            return data
    except Exception:
        pass
    return None


def fetch_share_html(url: str, timeout: float = 30.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        for charset in ("utf-8", "utf-8-sig", "latin-1"):
            try:
                return raw.decode(charset)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")
    except HTTPError as exc:
        if exc.code in (403, 429, 502, 503, 504):
            html = _curl_get_text(
                url,
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                timeout=timeout,
            )
            if html:
                return html
        raise


def looks_like_dead_share(html: str) -> bool:
    low = html.lower()
    return any(marker.lower() in low for marker in DEAD_SHARE_MARKERS)


# ---------------------------------------------------------------------------
# Fetching (Codex - public JSON API)
# ---------------------------------------------------------------------------

CODEX_SHARE_API = "https://chatgpt.com/backend-api/wham/shared_threads/"


def fetch_codex_thread(share_url: str, timeout: float = 30.0) -> dict:
    """Fetch a Codex shared thread as JSON.

    The Codex share page (https://chatgpt.com/s/cx_<id>) is rendered
    client-side from this public endpoint, so no browser is needed. The page
    itself sits behind Cloudflare, but the JSON API does not.
    """
    m = CODEX_ID_RE.search(share_url)
    if not m:
        raise ValueError(f"Invalid Codex share URL: {share_url}")
    api_url = CODEX_SHARE_API + m.group(0).lower()

    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except HTTPError as e:
        if e.code == 404:
            raise RuntimeError(
                "This Codex share link was not found. It may be private, "
                "deleted, or the link may be wrong."
            )
        raise RuntimeError(f"Codex returned HTTP {e.code}. Try again later.")
    except URLError as e:
        raise RuntimeError(f"Could not reach chatgpt.com: {e.reason}")

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise RuntimeError(f"Codex returned an unexpected response: {e}")

    if not isinstance(data, dict):
        raise RuntimeError("Codex returned an unexpected response shape.")
    return data


def fetch_gemini_conversation(share_url: str, timeout: float = 45.0) -> dict:
    """Read a public Gemini share through its public RPC using Python stdlib."""
    match = re.search(r"(?:share/|share\.gemini\.google/)([A-Za-z0-9_-]+)", share_url, re.I)
    if not match:
        raise ValueError(f"Invalid Gemini share URL: {share_url}")
    rpc_payload = json.dumps([None, match.group(1), [4]], separators=(",", ":"))
    f_req = json.dumps([[['ujx1Bf', rpc_payload, None, 'generic']]], separators=(",", ":"))
    body = urllib.parse.urlencode({"f.req": f_req}).encode("utf-8")
    endpoint = "https://gemini.google.com/_/BardChatUi/data/batchexecute?rpcids=ujx1Bf&rt=c"
    req = urllib.request.Request(endpoint, data=body, headers={
        "User-Agent": DEFAULT_UA,
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "Origin": "https://gemini.google.com",
        "Referer": "https://gemini.google.com/",
        "Accept": "*/*",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        raise RuntimeError(f"Gemini returned HTTP {exc.code}. Check that the share link is public.")
    except URLError as exc:
        raise RuntimeError(f"Could not reach Gemini: {exc.reason}")

    # Ignore anti-XSSI and length-prefix lines; JSON frames start with '['.
    for line in raw.removeprefix(")]}'").splitlines():
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            continue
        for item in frame if isinstance(frame, list) else []:
            if not isinstance(item, list) or len(item) < 3 or item[:2] != ["wrb.fr", "ujx1Bf"]:
                continue
            try:
                data = json.loads(item[2]) if isinstance(item[2], str) else item[2]
            except json.JSONDecodeError:
                continue
            if isinstance(data, list):
                return {"data": data, "title": _gemini_nested(data, [0, 2, 1]),
                        "model": _gemini_nested(data, [0, 2, 7, 2])}
    raise RuntimeError("Gemini did not return conversation data. The public link may be unavailable or Gemini's format may have changed.")


def _gemini_nested(value, path):
    try:
        for index in path:
            value = value[index]
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            chunks = []
            def collect(node):
                if isinstance(node, str) and node.strip():
                    chunks.append(node.strip())
                elif isinstance(node, list):
                    for child in node:
                        collect(child)
            collect(value)
            return "\n".join(chunks)
        return ""
    except (IndexError, TypeError):
        return ""


def extract_gemini_messages(conversation: dict) -> list[dict]:
    data = conversation.get("data") or []
    try:
        turns = data[0][1]
    except (IndexError, TypeError):
        turns = []
    messages: list[dict] = []
    for turn in turns if isinstance(turns, list) else []:
        if not isinstance(turn, list):
            continue
        user_text = _gemini_nested(turn, [2, 0]) or _gemini_nested(turn, [2])
        assistant_text = (
            _gemini_nested(turn, [3, 0, 0, 1])
            or _gemini_nested(turn, [3, 0, 1])
            or _gemini_nested(turn, [3, 0])
        )
        if user_text:
            messages.append({"role": "user", "text": user_text})
        if assistant_text:
            messages.append({"role": "assistant", "text": assistant_text, "model": conversation.get("model", "")})
    return messages


# ---------------------------------------------------------------------------
# Fetching with a rendered browser when a service uses a client-rendered page
# ---------------------------------------------------------------------------

def _playwright_venv_path() -> Path:
    override = os.environ.get("AI_EXPORTER_PLAYWRIGHT_VENV")
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        return base / "AI Chat Exporter" / ".playwright_venv"
    return Path(__file__).parent / ".playwright_venv"


_PLAYWRIGHT_VENV = _playwright_venv_path()
_INSTALL_PROGRESS_CALLBACK: Optional[Callable[[dict], None]] = None


def set_install_progress_callback(callback: Optional[Callable[[dict], None]]) -> None:
    """Set an optional UI callback for Claude's first-time browser setup."""
    global _INSTALL_PROGRESS_CALLBACK
    _INSTALL_PROGRESS_CALLBACK = callback


def _emit_install_progress(kind: str, **values) -> None:
    """Send setup progress to an attached desktop interface or the CLI stream."""
    event = {"kind": kind, **values}
    if _INSTALL_PROGRESS_CALLBACK:
        _INSTALL_PROGRESS_CALLBACK(event)
    else:
        print("EXPORT_PROGRESS " + json.dumps(event), flush=True)


def _download_label(line: str, default: str) -> str:
    lowered = line.lower()
    if "playwright" in lowered:
        return "Playwright"
    if "chromium" in lowered or "chrome" in lowered:
        return "Chromium"
    if "ffmpeg" in lowered:
        return "FFmpeg"
    return default


def _run_install_with_progress(command: list[str], stage: str) -> int:
    """Run an installer and convert its byte/percentage output to progress events."""
    try:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )
    except OSError as exc:
        print(f"Could not start installer: {exc}", file=sys.stderr, flush=True)
        return 1

    label = stage
    last_bytes = last_total = 0
    last_time = time.monotonic()
    speed = 0.0
    recent_output: list[str] = []
    byte_progress_re = re.compile(r"\bProgress\s+(\d+)\s+of\s+(\d+)\b")
    browser_progress_re = re.compile(r"\|[^|]*\|\s*(\d{1,3})%\s+of\s+([\d.]+)\s*MiB")

    assert process.stdout is not None
    for line in process.stdout:
        clean = line.strip()
        if clean:
            recent_output = (recent_output + [clean])[-30:]
        if "Downloading " in line:
            label = _download_label(line, stage)

        match = byte_progress_re.search(line)
        if match:
            downloaded, total = int(match.group(1)), int(match.group(2))
            estimated = False
        else:
            match = browser_progress_re.search(line)
            if not match:
                continue
            percentage = min(100, int(match.group(1)))
            total = int(float(match.group(2)) * 1024 * 1024)
            downloaded = total * percentage // 100
            estimated = True

        if total <= 0:
            continue
        now = time.monotonic()
        new_download = total != last_total or downloaded < last_bytes
        if new_download:
            label = _download_label(line, label)
            last_bytes = downloaded
            last_total = total
            last_time = now
            speed = 0.0
        elapsed = now - last_time
        if not new_download and elapsed > 0 and downloaded >= last_bytes:
            measured_speed = (downloaded - last_bytes) / elapsed
            if measured_speed > 0:
                speed = measured_speed
        remaining = max(0, total - downloaded)
        _emit_install_progress(
            "download", label=label, downloaded=downloaded, total=total,
            speed=int(speed), eta=int(remaining / speed) if speed > 0 else None,
            estimated=estimated,
        )
        last_bytes, last_time = downloaded, now

    return_code = process.wait()
    if return_code:
        for message in recent_output[-12:]:
            print(message, file=sys.stderr, flush=True)
    return return_code


def playwright_ready() -> bool:
    """Return whether Playwright and its Chromium executable are available."""
    try:
        import playwright  # noqa: F401
        if _playwright_browser_ready(Path(sys.executable)):
            return True
    except ImportError:
        pass
    venv_python = _get_venv_python()
    return bool(
        venv_python and venv_python.exists()
        and _venv_has_playwright(venv_python)
        and _playwright_browser_ready(venv_python)
    )


def _playwright_browser_ready(python: Path) -> bool:
    """Check for the Playwright package and a usable browser (system Chrome or Chromium)."""
    if _system_chrome_path():
        return True
    probe = (
        "from pathlib import Path; from playwright.sync_api import sync_playwright; "
        "p=sync_playwright().start(); print(p.chromium.executable_path); p.stop()"
    )
    try:
        result = subprocess.run(
            [str(python), "-c", probe], capture_output=True, text=True, timeout=20,
        )
        executable = result.stdout.strip().splitlines()[-1] if result.returncode == 0 and result.stdout.strip() else ""
        return bool(executable and Path(executable).is_file())
    except (OSError, subprocess.SubprocessError, IndexError):
        return False


def _system_chrome_path() -> Optional[str]:
    """Find an already-installed browser so Claude export need not download Chromium."""
    candidates = []
    if sys.platform == "darwin":
        candidates.extend([
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ])
    elif sys.platform == "win32":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                candidates.append(Path(base) / "Google/Chrome/Application/chrome.exe")
    else:
        chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
        if chrome:
            return chrome
    return str(next((path for path in candidates if path.is_file()), "")) or None


def playwright_setup_available() -> bool:
    """Whether this run can create a Python environment for Claude support."""
    if not getattr(sys, "frozen", False):
        return True
    return bool(shutil.which("python3") or shutil.which("python"))


def ensure_playwright():
    """Ensure Playwright Python package and Chromium browser are installed.

    Uses a local virtual environment to avoid PEP 668 restrictions on
    externally-managed Python installations (Homebrew, etc.).
    """
    # Playwright may be installed while its browser download is missing. This
    # can happen if the first setup was interrupted after pip completed.
    try:
        import playwright  # noqa: F401
        current_python = Path(sys.executable)
        if _playwright_browser_ready(current_python):
            return True
        _emit_install_progress("phase", label="Downloading Chromium")
        if _run_install_with_progress(
            [str(current_python), "-m", "playwright", "install", "chromium"],
            "Browser component",
        ) == 0 and _playwright_browser_ready(current_python):
            _emit_install_progress("complete")
            return True
        print("Chromium could not be installed for the current Playwright environment.", file=sys.stderr, flush=True)
        return False
    except ImportError:
        pass

    # Check if our local venv exists and has playwright
    venv_python = _get_venv_python()
    if venv_python and _venv_has_playwright(venv_python):
        if _playwright_browser_ready(venv_python):
            return True
        _emit_install_progress("phase", label="Downloading Chromium")
        if _run_install_with_progress(
            [str(venv_python), "-m", "playwright", "install", "chromium"],
            "Browser component",
        ) == 0 and _playwright_browser_ready(venv_python):
            _emit_install_progress("complete")
            return True
        print("Chromium could not be installed. Please check your internet connection and try again.", file=sys.stderr, flush=True)
        return False

    bootstrap_python = sys.executable
    if getattr(sys, "frozen", False):
        bootstrap_python = shutil.which("python3") or shutil.which("python") or ""
        if not bootstrap_python:
            print(
                "Claude export in the portable app needs Python 3 to set up its browser support. "
                "ChatGPT and Codex exports do not need it.",
                file=sys.stderr,
            )
            return False

    _emit_install_progress("phase", label="Preparing Claude browser support")

    # Create venv if it doesn't exist
    if not venv_python or not venv_python.exists():
        _emit_install_progress("phase", label="Preparing Python environment")
        try:
            result = subprocess.run(
                [bootstrap_python, "-m", "venv", str(_PLAYWRIGHT_VENV)],
                capture_output=True,
                text=True,
            )
            if result.returncode:
                raise subprocess.CalledProcessError(
                    result.returncode, result.args, result.stdout, result.stderr
                )
            venv_python = _get_venv_python()
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"Failed to create venv: {e}", file=sys.stderr, flush=True)
            print("Please install manually: pip install playwright && playwright install chromium", file=sys.stderr)
            return False

    if not venv_python or not venv_python.exists():
        print("Could not find venv python", file=sys.stderr)
        return False

    # Install playwright in the venv
    _emit_install_progress("phase", label="Downloading Playwright package")
    if _run_install_with_progress(
        [str(venv_python), "-m", "pip", "install", "playwright", "--progress-bar", "on"],
        "Playwright package",
    ):
        print("Failed to install Playwright package.", file=sys.stderr, flush=True)
        return False

    # Reuse the user's installed Chrome instead of downloading another browser.
    if _system_chrome_path():
        _emit_install_progress("complete")
        return True

    _emit_install_progress("phase", label="Downloading Chromium")
    if _run_install_with_progress(
        [str(venv_python), "-m", "playwright", "install", "chromium"],
        "Browser component",
    ):
        print("Failed to install Chromium.", file=sys.stderr, flush=True)
        return False

    _emit_install_progress("complete")
    return True


def _get_venv_python() -> Optional[Path]:
    """Get the Python executable from the local venv."""
    if sys.platform == "win32":
        return _PLAYWRIGHT_VENV / "Scripts" / "python.exe"
    return _PLAYWRIGHT_VENV / "bin" / "python3"


def _venv_has_playwright(venv_python: Path) -> bool:
    """Check if the venv has playwright installed."""
    try:
        result = subprocess.run(
            [str(venv_python), "-c", "import playwright; print('ok')"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode == 0 and "ok" in result.stdout
    except Exception:
        return False


def fetch_claude_snapshot(share_url: str, timeout: float = 60.0) -> dict:
    """Use Playwright to fetch Claude share snapshot data.

    Claude's share pages are protected by Cloudflare, so we need a real browser
    to capture the API response from /api/chat_snapshots/<uuid>.

    Runs Playwright as a subprocess using the venv's Python to avoid
    import path issues.
    """
    if not ensure_playwright():
        raise RuntimeError(
            "Playwright is required for Claude support but could not be installed.\n"
            "Install manually: pip install playwright && playwright install chromium"
        )

    # Extract share ID from URL
    m = SHARE_ID_RE.search(share_url)
    if not m:
        raise ValueError(f"Invalid Claude share URL: {share_url}")
    share_id = m.group(1)

    # Create a temporary script to run Playwright with stealth settings
    # to bypass Cloudflare Turnstile protection
    browser_channel = "chrome" if _system_chrome_path() else None
    script = f'''
import json
import sys
import time

if sys.getrecursionlimit() < 10000:
    sys.setrecursionlimit(10000)
from playwright.sync_api import sync_playwright

share_url = {share_url!r}
snapshot_data = None

def handle_response(response):
    global snapshot_data
    url = response.url
    if "/api/chat_snapshots/" in url:
        try:
            body = response.text()
            if body and len(body) > 10:
                snapshot_data = response.json()
        except Exception:
            pass

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel={browser_channel!r},
        headless=True,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"]
    )
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        viewport={{"width": 1920, "height": 1080}},
        locale="en-US",
    )
    page = context.new_page()
    # Remove webdriver property to avoid Cloudflare detection
    page.add_init_script(
        'Object.defineProperty(navigator, "webdriver", {{get: () => undefined}})'
    )
    page.on("response", handle_response)
    try:
        page.goto(share_url, wait_until="domcontentloaded", timeout={int(timeout * 1000)})
        # Poll for the snapshot API response (up to 60s for Cloudflare challenge)
        deadline = time.time() + 60
        while snapshot_data is None and time.time() < deadline:
            page.wait_for_timeout(1000)
    finally:
        browser.close()

if snapshot_data:
    print(json.dumps(snapshot_data))
else:
    print(json.dumps({{"error": "No snapshot data captured"}}))
    sys.exit(1)
'''

    # Determine which Python to use
    venv_python = _get_venv_python()
    if venv_python and venv_python.exists() and _venv_has_playwright(venv_python):
        python_cmd = str(venv_python)
    else:
        python_cmd = sys.executable

    # Run the script
    try:
        result = subprocess.run(
            [python_cmd, "-c", script],
            capture_output=True,
            text=True,
            timeout=timeout + 30,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Playwright script failed: {result.stderr}")
        snapshot_data = json.loads(result.stdout)
        if "error" in snapshot_data:
            raise RuntimeError(snapshot_data["error"])
        return snapshot_data
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Failed to parse Playwright output: {e}")
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude fetch timed out. The share link may be invalid.")


def fetch_claude_conversation(share_url: str, timeout: float = 60.0) -> Optional[dict]:
    """Use Playwright to fetch Claude conversation data via the authenticated API.

    When the user is logged into Claude in their browser, the share page
    also loads conversation data via /api/organizations/{orgId}/chat_conversations/{convId}.
    This API includes all content including files and pasted content,
    unlike the share snapshot API which hides files.

    Returns the conversation data if available, None otherwise.
    """
    if not ensure_playwright():
        return None

    m = SHARE_ID_RE.search(share_url)
    if not m:
        return None
    share_id = m.group(1)

    # Playwright script that intercepts BOTH snapshot and conversation API calls
    browser_channel = "chrome" if _system_chrome_path() else None
    script = f'''
import json
import sys
import time

if sys.getrecursionlimit() < 10000:
    sys.setrecursionlimit(10000)
from playwright.sync_api import sync_playwright

share_url = {share_url!r}
snapshot_data = None
conversation_data = None

# We need to find the conversation ID from the snapshot, then fetch it
conv_id = None
org_id = None

# First, capture the snapshot to get conversation_uuid
snapshot_url_pattern = "/api/chat_snapshots/"
conv_url_pattern = "/api/organizations/"

def handle_response(response):
    global snapshot_data, conversation_data, conv_id, org_id
    url = response.url
    
    if snapshot_url_pattern in url:
        try:
            body = response.text()
            if body and len(body) > 10:
                snapshot_data = response.json()
                conv_id = snapshot_data.get("conversation_uuid")
                # Try to extract org_id from URL patterns
                import re
                org_match = re.search(r"/api/organizations/([^/]+)/", url)
                if org_match:
                    org_id = org_match.group(1)
        except Exception:
            pass
    
    # Also capture conversation API calls (if user is logged in)
    if conv_url_pattern in url and "/chat_conversations/" in url:
        try:
            body = response.text()
            if body and len(body) > 10:
                conversation_data = response.json()
        except Exception:
            pass

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel={browser_channel!r},
        headless=True,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"]
    )
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        viewport={{"width": 1920, "height": 1080}},
        locale="en-US",
    )
    page = context.new_page()
    page.add_init_script(
        'Object.defineProperty(navigator, "webdriver", {{get: () => undefined}})'
    )
    page.on("response", handle_response)
    
    try:
        page.goto(share_url, wait_until="domcontentloaded", timeout={int(timeout * 1000)})
        # Wait for data to load
        deadline = time.time() + 60
        while time.time() < deadline:
            page.wait_for_timeout(1000)
            if snapshot_data:
                break
        
        # If we have conv_id but no conversation_data yet, wait a bit more
        # for the authenticated API call to complete
        if conv_id and not conversation_data:
            deadline2 = time.time() + 15
            while time.time() < deadline2:
                page.wait_for_timeout(1000)
                if conversation_data:
                    break
    finally:
        browser.close()

# Output both results
result = {{
    "snapshot": snapshot_data,
    "conversation": conversation_data,
    "conversation_id": conv_id,
    "organization_id": org_id,
}}
print(json.dumps(result))
'''

    venv_python = _get_venv_python()
    if venv_python and venv_python.exists() and _venv_has_playwright(venv_python):
        python_cmd = str(venv_python)
    else:
        python_cmd = sys.executable

    try:
        result = subprocess.run(
            [python_cmd, "-c", script],
            capture_output=True,
            text=True,
            timeout=timeout + 30,
        )
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
        # Return conversation data if available (has files), otherwise snapshot
        if data.get("conversation"):
            return data["conversation"]
        return data.get("snapshot")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# ChatGPT: Extracting stream payloads
# ---------------------------------------------------------------------------

ENQUEUE_RE = re.compile(
    r"window\.__reactRouterContext\.streamController\.enqueue\(\s*(\"(?:[^\"\\]|\\.)*\")\s*\)",
    re.S,
)


def extract_stream_payloads(html: str) -> list[str]:
    """Return the raw (still JS-escaped) string payloads of every
    streamController.enqueue call, in document order."""
    payloads: list[str] = []
    for m in ENQUEUE_RE.finditer(html):
        payloads.append(m.group(1))
    return payloads


def decode_js_string(js_str: str) -> str:
    """Decode a JS double-quoted string literal ("...") to its real text,
    including surrogate pairs like \\ud83d\\ude00."""
    try:
        return json.loads(js_str)
    except Exception:
        pass
    # Fallback: manual unescape
    body = js_str[1:-1] if len(js_str) >= 2 and js_str[0] == '"' else js_str

    def unesc(match: re.Match) -> str:
        esc = match.group(0)
        c = esc[1]
        if c == "n":
            return "\n"
        if c == "t":
            return "\t"
        if c == "r":
            return "\r"
        if c == "b":
            return "\b"
        if c == "f":
            return "\f"
        if c == "0":
            return "\0"
        if c == "x":
            return chr(int(match.group(1), 16))
        if c == "u":
            return chr(int(match.group(1), 16))
        return c

    body = re.sub(r"\\x([0-9a-fA-F]{2})", unesc, body)
    body = re.sub(r"\\u([0-9a-fA-F]{4})", unesc, body)
    body = re.sub(r"\\([ntrbf0\"\\/'])", unesc, body)
    # Combine UTF-16 surrogate pairs
    return body.encode("utf-16", "surrogatepass").decode("utf-16", errors="replace")


# ---------------------------------------------------------------------------
# Octane signal decoding (ChatGPT current format)
# ---------------------------------------------------------------------------

def decode_octane_value(val):
    """Decode ChatGPT Octane signal serialized values:
    ['string', 'text'], ['number', 123], ['boolean', true], ['null'],
    ['array', [...]], ['object', [[k1, v1], [k2, v2]]]
    """
    if not isinstance(val, list) or not val:
        return val
    tag = val[0]
    if tag in ("string", "number", "boolean"):
        return val[1] if len(val) > 1 else ""
    if tag == "null":
        return None
    if tag == "array":
        return [decode_octane_value(x) for x in (val[1] if len(val) > 1 else [])]
    if tag == "object":
        pairs = val[1] if len(val) > 1 else []
        return {k: decode_octane_value(v) for k, v in pairs}
    return [decode_octane_value(x) for x in val]


def extract_octane_conversation(html: str) -> tuple[Optional[dict], Optional[list[dict]]]:
    """Extract conversation messages from ChatGPT's Octane state embedded in script tags."""
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    best_msgs: list[dict] = []
    best_raw = None
    title = ""
    tm = re.search(r"<title>(.*?)(?:\s*-\s*ChatGPT)?</title>", html, re.I)
    if tm:
        title = tm.group(1).replace("ChatGPT - ", "").strip()

    for s in scripts:
        if "conversation-state" in s:
            try:
                data = json.loads(s)
                for sc in data.get("scopes", []):
                    for entry in sc.get("entries", []):
                        if entry.get("key") == "conversation-state":
                            dec = decode_octane_value(entry.get("value"))
                            if isinstance(dec, dict) and "messages" in dec:
                                msgs = dec["messages"]
                                if isinstance(msgs, list) and len(msgs) > len(best_msgs):
                                    best_msgs = msgs
                                    best_raw = dec
            except Exception:
                pass

    if not best_msgs:
        return None, None

    parsed: list[dict] = []
    for m in best_msgs:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or "").lower()
        if role not in VISIBLE_ROLES:
            continue
        content = m.get("content") or ""
        masked = m.get("maskedUploads") or []
        if isinstance(masked, list) and "image" in masked:
            content = "[Image]\n" + str(content) if content else "[Image]"
        text = str(content).strip()
        if not text:
            continue
        parsed.append({
            "role": role,
            "text": text,
            "model": str(m.get("model") or ""),
        })

    conv = {"title": title, "raw": best_raw} if title or best_raw else None
    return conv, (parsed if parsed else None)


# ---------------------------------------------------------------------------
# Turbo-stream decoding (ChatGPT)
# ---------------------------------------------------------------------------

HOLE = -1
NAN = -2
NEG_INF = -3
NEG_ZERO = -4
NULL = -5
POS_INF = -6
UNDEFINED = -7


class TurboStreamDecoder:
    def __init__(self) -> None:
        self.rows: list = []
        self._cache: dict[int, object] = {}
        self._resolving: set[int] = set()

    def feed(self, chunk_text: str) -> None:
        text = chunk_text.strip()
        if not text:
            return
        # Deferred promise payload: P<id>:<json>
        m = re.match(r"^P(\d+):(.*)$", text, re.S)
        if m:
            promise_row = int(m.group(1))
            try:
                value = json.loads(m.group(2))
            except json.JSONDecodeError:
                return
            while len(self.rows) <= promise_row:
                self.rows.append(None)
            self.rows[promise_row] = value
            self._cache.pop(promise_row, None)
            return
        # Otherwise: a JSON array = the full row table.
        try:
            table = json.loads(text)
        except json.JSONDecodeError:
            return
        if isinstance(table, list):
            if not self.rows:
                self.rows = table
            else:
                for i, row in enumerate(table):
                    if i < len(self.rows):
                        self.rows[i] = row
                    else:
                        self.rows.append(row)
                self._cache.clear()

    def decode(self):
        if not self.rows:
            return None
        return self._resolve(0)

    def _resolve(self, index: int):
        if index in self._cache:
            return self._cache[index]
        if index < 0 or index >= len(self.rows):
            return None
        if index in self._resolving:
            return None
        self._resolving.add(index)
        try:
            value = self._resolve_value(self.rows[index])
        finally:
            self._resolving.discard(index)
        self._cache[index] = value
        return value

    def _resolve_value(self, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return self._sentinel_or_row(value)
        if isinstance(value, str):
            m = re.fullmatch(r"_(\d+)", value)
            if m:
                return self._sentinel_or_row(int(m.group(1)))
            return value
        if isinstance(value, list):
            return self._resolve_tagged(value)
        if isinstance(value, dict):
            out: dict = {}
            for k, v in value.items():
                km = re.fullmatch(r"_(\d+)", str(k))
                if km:
                    key_idx = int(km.group(1))
                    key = self._resolve(key_idx)
                    resolved_v = self._resolve(v) if isinstance(v, int) and not isinstance(v, bool) else self._resolve_value(v)
                else:
                    key = k
                    resolved_v = self._resolve_value(v)
                out[key] = resolved_v
            return out
        return value

    def _sentinel_or_row(self, number):
        if isinstance(number, float):
            return number
        if number == HOLE:
            return None
        if number == NAN:
            return float("nan")
        if number == NEG_INF:
            return float("-inf")
        if number == NEG_ZERO:
            return -0.0
        if number == NULL:
            return None
        if number == POS_INF:
            return float("inf")
        if number == UNDEFINED:
            return None
        return self._resolve(number)

    def _resolve_tagged(self, arr: list):
        if not arr:
            return []
        head = arr[0]
        if head == "D":
            try:
                return datetime.fromtimestamp(float(arr[1]) / 1000.0, tz=timezone.utc)
            except (ValueError, OSError, OverflowError):
                return arr
        if head == "B":
            try:
                return int(arr[1])
            except (ValueError, TypeError):
                return arr
        if head == "U":
            return arr[1] if len(arr) > 1 else arr
        if head == "S":
            return {self._resolve_value(v) for v in arr[1:]}
        if head == "M":
            out = {}
            for i in range(1, len(arr) - 1, 2):
                out[self._resolve_value(arr[i])] = self._resolve_value(arr[i + 1])
            return out
        if head == "N":
            inner = arr[1] if len(arr) > 1 else {}
            return self._resolve_value(inner) if isinstance(inner, dict) else inner
        if head in ("E", "Y", "P", "R"):
            return arr
        return [self._resolve_value(v) for v in arr]


def parse_stream_rows(payloads: list[str]):
    decoder = TurboStreamDecoder()
    for p in payloads:
        decoder.feed(decode_js_string(p))
    return decoder


# ---------------------------------------------------------------------------
# Finding the conversation in decoded data (ChatGPT)
# ---------------------------------------------------------------------------

def walk(value, seen=None):
    if seen is None:
        seen = set()
    if isinstance(value, dict):
        if id(value) in seen:
            return
        seen.add(id(value))
        yield value
        for v in value.values():
            yield from walk(v, seen)
    elif isinstance(value, list):
        for v in value:
            yield from walk(v, seen)


def find_conversation(root) -> Optional[dict]:
    candidates: list[dict] = []
    for d in walk(root):
        if isinstance(d.get("nodes"), list) and d.get("nodes"):
            candidates.append(d)
        elif isinstance(d.get("messages"), list) and d.get("messages"):
            candidates.append(d)
        elif isinstance(d.get("linear_conversation"), list) and d.get("linear_conversation"):
            d["nodes"] = d["linear_conversation"]
            candidates.append(d)
    if not candidates:
        return None
    candidates.sort(key=lambda d: len(d.get("nodes") or d.get("messages")), reverse=True)
    return candidates[0]


def extract_message_wrappers(conversation: dict) -> list:
    for key in ("nodes", "linear_conversation", "messages"):
        seq = conversation.get(key)
        if isinstance(seq, list):
            return [n for n in seq if isinstance(n, dict)]
    mapping = conversation.get("mapping")
    if isinstance(mapping, dict):
        return [n for n in mapping.values() if isinstance(n, dict)]
    return []


# ---------------------------------------------------------------------------
# Message extraction
# ---------------------------------------------------------------------------

ROLE_KEYS = ("role", "author_role", "author", "sender")
CONTENT_KEYS = ("content", "message_content", "parts")
TEXT_KEYS = ("text", "text_value", "value")


def get_first(d: dict, keys, default=None):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def message_role(msg: dict) -> str:
    role = get_first(msg, ROLE_KEYS, "")
    if isinstance(role, dict):
        role = get_first(role, ("role",), "")
    if isinstance(role, dict):
        role = get_first(role, ("role",), "")
    # Claude uses "sender" with values "human"/"assistant"
    role_str = str(role or "").lower()
    if role_str == "human":
        return "user"
    return role_str


def message_text(msg: dict) -> str:
    """Pull human-readable text out of a message's content."""
    content = get_first(msg, CONTENT_KEYS)

    if isinstance(content, dict):
        nested = get_first(content, CONTENT_KEYS)
        if nested is not None:
            content = nested

    chunks: list[str] = []

    def add_text(t: str) -> None:
        if t and t.strip():
            chunks.append(t.strip())

    def handle_part(part) -> None:
        if isinstance(part, str):
            add_text(part)
            return
        if not isinstance(part, dict):
            if part is not None:
                add_text(str(part))
            return
        ptype = str(get_first(part, ("content_type", "type", "mime_type"), "")).lower()
        if ptype in ("text", "text/plain"):
            nested = get_first(part, ("parts",))
            if isinstance(nested, list):
                for sub in nested:
                    handle_part(sub)
                return
            add_text(str(get_first(part, TEXT_KEYS, "")))
            return
        if "image" in ptype or ptype in ("upload_image", "generated_image"):
            name = get_first(part, ("name", "file_name", "title"), "")
            chunks.append(f"[Image{' ' + str(name) if name else ''}]")
            return
        if ptype in ("upload_file", "file", "attachment"):
            name = get_first(part, ("name", "file_name", "title"), "")
            chunks.append(f"[File{' ' + str(name) if name else ''}]")
            return
        if ptype in ("audio", "audio_transcript"):
            t = get_first(part, ("transcript", "text"), "")
            if t:
                add_text(str(t))
            else:
                add_text("[Audio]")
            return
        if ptype in ("execution_output", "code", "eval"):
            add_text(str(get_first(part, TEXT_KEYS, "")))
            return
        if "reasoning" in ptype or "thought" in ptype:
            return
        # Claude tool_use blocks
        if ptype == "tool_use":
            tool_name = get_first(part, ("name",), "")
            tool_input = get_first(part, ("input",), "")
            if tool_input:
                chunks.append(f"[Tool: {tool_name}]")
            return
        if ptype == "tool_result":
            return
        # Generic fallback
        t = get_first(part, TEXT_KEYS)
        if isinstance(t, str):
            add_text(t)
        elif "text" in part and isinstance(part["text"], str):
            add_text(part["text"])

    def handle_content_dict(d: dict) -> None:
        parts = get_first(d, ("parts",))
        if isinstance(parts, list):
            for part in parts:
                handle_part(part)
            return
        ptype = str(get_first(d, ("content_type", "type", "mime_type"), "")).lower()
        if ptype in ("text", "text/plain") or not ptype:
            t = get_first(d, TEXT_KEYS)
            if isinstance(t, str):
                add_text(t)
            else:
                parts = d.get("parts")
                if isinstance(parts, list):
                    for part in parts:
                        handle_part(part)
            return
        if "reasoning" in ptype or "thought" in ptype:
            return
        handle_part(d)

    if isinstance(content, str):
        add_text(content)
    elif isinstance(content, list):
        for part in content:
            handle_part(part)
    elif isinstance(content, dict):
        handle_content_dict(content)

    # Fallbacks for unusual shapes
    if not chunks:
        for key in TEXT_KEYS:
            t = msg.get(key)
            if isinstance(t, str) and t.strip():
                add_text(t)
                break

    merged: list[str] = []
    for chunk in chunks:
        if merged and not chunk.startswith("[") and not merged[-1].startswith("["):
            merged[-1] = merged[-1] + "\n" + chunk
        else:
            merged.append(chunk)
    return "\n".join(merged).strip()


def message_meta(msg: dict) -> str:
    model = msg.get("metadata") or {}
    model_slug = ""
    if isinstance(model, dict):
        model_slug = str(model.get("model_slug") or model.get("default_model_slug") or "")
    return model_slug


def extract_messages(conversation: dict) -> list[dict]:
    wrappers = extract_message_wrappers(conversation)

    by_id: dict[str, dict] = {}
    for w in wrappers:
        msg = w.get("message") if isinstance(w.get("message"), dict) else w
        mid = w.get("id") or (msg.get("id") if isinstance(msg, dict) else None)
        if mid:
            by_id[str(mid)] = w

    ordered: list[dict] = []

    def emit(msg_dict: dict):
        role = message_role(msg_dict)
        if role not in VISIBLE_ROLES:
            return
        text = message_text(msg_dict)
        if not text:
            return
        ordered.append(
            {
                "role": role,
                "text": text,
                "model": message_meta(msg_dict),
            }
        )

    def wrapper_message(w: dict) -> dict:
        m = w.get("message")
        return m if isinstance(m, dict) else w

    def children_of(w: dict) -> list[str]:
        m = wrapper_message(w)
        ch = w.get("children") or m.get("children")
        return [str(c) for c in ch] if isinstance(ch, list) else []

    visited: set[str] = set()

    def dfs(start_id: str):
        stack = [start_id]
        while stack:
            node_id = stack.pop()
            if node_id in visited or node_id not in by_id:
                continue
            visited.add(node_id)
            w = by_id[node_id]
            emit(wrapper_message(w))
            stack.extend(reversed(children_of(w)))

    referenced: set[str] = set()
    for w in wrappers:
        for c in children_of(w):
            referenced.add(c)

    roots = [wid for wid in by_id if wid not in referenced]
    if roots and by_id:
        for r in roots:
            dfs(r)
        for w in wrappers:
            msg = wrapper_message(w)
            wid = w.get("id") or msg.get("id")
            if wid and str(wid) not in visited:
                emit(msg)
    else:
        for w in wrappers:
            emit(wrapper_message(w))

    return ordered


# ---------------------------------------------------------------------------
# Claude-specific message extraction
# ---------------------------------------------------------------------------

def extract_claude_messages(snapshot: dict) -> list[dict]:
    """Extract messages from Claude's chat_snapshots or conversation API response.

    Supports:
      - Snapshot API: chat_messages array with direct text or content blocks
      - Conversation API: messages array with content blocks and attachments
    """
    messages = []
    chat_messages = snapshot.get("chat_messages") or snapshot.get("messages") or []

    for msg in chat_messages:
        if not isinstance(msg, dict):
            continue
        sender = msg.get("sender") or msg.get("role") or ""
        role = "user" if sender in ("human", "user") else "assistant"

        if role not in VISIBLE_ROLES:
            continue

        text_parts = []
        direct_text = str(msg.get("text") or "").strip()
        if direct_text:
            text_parts.append(direct_text)

        content_blocks = msg.get("content") or []
        for block in content_blocks:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type", "")

            if block_type == "text":
                t = str(block.get("text") or "").strip()
                if t and t not in direct_text:
                    text_parts.append(t)

            elif block_type == "tool_use":
                tool_name = block.get("name", "")
                if tool_name:
                    text_parts.append(f"[Tool: {tool_name}]")

            elif block_type == "tool_result":
                result_content = block.get("content", "")
                if isinstance(result_content, str) and result_content.strip():
                    text_parts.append(result_content.strip())
                elif isinstance(result_content, list):
                    for sub in result_content:
                        if isinstance(sub, dict) and sub.get("type") == "text":
                            t = str(sub.get("text") or "").strip()
                            if t:
                                text_parts.append(t)

            elif block_type == "file":
                file_name = block.get("name") or block.get("file_name") or "file"
                file_content = str(block.get("content") or block.get("text") or "").strip()
                if file_content:
                    text_parts.append(f"[File: {file_name}]\n{file_content}")
                else:
                    text_parts.append(f"[File: {file_name}]")

            elif block_type == "image":
                image_name = block.get("name") or "image"
                text_parts.append(f"[Image: {image_name}]")

            elif block_type == "pasted_content":
                pasted_text = str(block.get("text") or block.get("content") or "").strip()
                if pasted_text:
                    text_parts.append(f"[Pasted Content]\n{pasted_text}")

        files = msg.get("files") or []
        for f in files:
            if isinstance(f, dict):
                file_name = f.get("name") or f.get("file_name") or "file"
                file_content = str(f.get("content") or f.get("text") or "").strip()
                if file_content:
                    text_parts.append(f"[File: {file_name}]\n{file_content}")
                else:
                    text_parts.append(f"[File: {file_name}]")

        attachments = msg.get("attachments") or []
        for att in attachments:
            if isinstance(att, dict):
                aname = att.get("file_name") or att.get("name") or "attachment"
                text_parts.append(f"[Attachment: {aname}]")

        text = "\n\n".join(text_parts).strip()
        if not text:
            continue

        messages.append({
            "role": role,
            "text": text,
            "model": "",
        })

    return messages


# ---------------------------------------------------------------------------
# Codex-specific message extraction
# ---------------------------------------------------------------------------

def _codex_user_text(item: dict) -> str:
    """Join the text blocks of a Codex userMessage."""
    chunks: list[str] = []
    for block in item.get("content") or []:
        if not isinstance(block, dict):
            continue
        btype = str(block.get("type") or "").lower()
        if btype == "text":
            t = block.get("text")
            if isinstance(t, str) and t.strip():
                chunks.append(t.strip())
        elif "image" in btype:
            chunks.append("[Image]")
        elif btype in ("file", "attachment", "upload_file"):
            name = block.get("name") or block.get("file_name") or ""
            chunks.append(f"[File{' ' + str(name) if name else ''}]")
    return "\n".join(chunks)


def _codex_diff_stats(diff: str) -> str:
    added = removed = 0
    for line in (diff or "").splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return f"+{added} -{removed}"


def _codex_file_change_text(item: dict) -> str:
    changes = [c for c in (item.get("changes") or []) if isinstance(c, dict)]
    if not changes:
        return ""
    lines = [f"[Files changed: {len(changes)}]"]
    for change in changes:
        path = str(change.get("path") or "unknown")
        lines.append(f"- {path} ({_codex_diff_stats(change.get('diff') or '')})")
    return "\n".join(lines)


def extract_codex_messages(thread: dict) -> list[dict]:
    """Extract the visible transcript from a Codex shared thread.

    A Codex thread is a list of turns; each turn holds typed items such as
    userMessage, agentMessage, reasoning, fileChange and imageGeneration.
    Reasoning is internal, so it is skipped (like ChatGPT reasoning parts).
    """
    messages: list[dict] = []

    def emit(role: str, text: str, label: str = "") -> None:
        text = html_mod.unescape(text or "").strip()
        if not text:
            return
        messages.append({"role": role, "text": text, "model": "", "label": label})

    for turn in thread.get("turns") or []:
        if not isinstance(turn, dict):
            continue
        for item in turn.get("items") or []:
            if not isinstance(item, dict):
                continue
            itype = str(item.get("type") or "")
            if itype == "userMessage":
                emit("user", _codex_user_text(item))
            elif itype == "agentMessage":
                emit("assistant", str(item.get("text") or ""))
            elif itype == "fileChange":
                emit("assistant", _codex_file_change_text(item), label="Codex (files)")
            elif itype == "imageGeneration":
                asset = str(item.get("result") or "").rsplit("/", 1)[-1]
                emit(
                    "assistant",
                    f"[Image generated{': ' + asset if asset else ''}]",
                    label="Codex (image)",
                )
            # reasoning and other internal items are skipped

    return messages


# ---------------------------------------------------------------------------
# DOM fallback (ChatGPT)
# ---------------------------------------------------------------------------

def parse_dom_fallback(html: str) -> Optional[list[dict]]:
    messages: list[dict] = []
    pattern = re.compile(
        r'data-message-author-role="([a-z]+)"[^>]*>(.*?)</(?:div|p)>', re.S
    )
    for m in pattern.finditer(html):
        role, inner = m.group(1), m.group(2)
        text = re.sub(r"<[^>]+>", " ", inner)
        text = html_mod.unescape(text)
        text = re.sub(r"[ \t]+", " ", text).strip()
        if text:
            messages.append({"role": role.lower(), "text": text, "model": ""})
    return messages or None


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def wrap_text(text: str, width: int = 100) -> str:
    out_lines: list[str] = []
    in_code = False
    for raw_line in text.split("\n"):
        if raw_line.strip().startswith("```"):
            in_code = not in_code
            out_lines.append(raw_line)
            continue
        if in_code or len(raw_line) <= width:
            out_lines.append(raw_line)
            continue
        current = ""
        for word in raw_line.split(" "):
            if len(current) + len(word) + 1 > width and current:
                out_lines.append(current.rstrip())
                current = word
            else:
                current = (current + " " + word).strip() if current else word
        if current:
            out_lines.append(current)
    return "\n".join(out_lines)


def render_transcript(
    conversation: Optional[dict],
    messages: list[dict],
    source_url: str,
    service: str = "chatgpt",
) -> str:
    title = ""
    if isinstance(conversation, dict):
        t = conversation.get("title") or conversation.get("name") or conversation.get("snapshot_name")
        if isinstance(t, str):
            title = t.strip()

    # Service-specific labels
    if service == "claude":
        header_label = "Claude Conversation Transcript"
        role_labels = {
            "user": "USER",
            "assistant": "Claude",
        }
    elif service == "gemini":
        header_label = "Gemini Conversation Transcript"
        role_labels = {"user": "USER", "assistant": "Gemini"}
    elif service == "codex":
        header_label = "Codex Conversation Transcript"
        role_labels = {"user": "USER", "assistant": "Codex"}
    else:
        header_label = "ChatGPT Conversation Transcript"
        role_labels = {
            "user": "USER",
            "assistant": "ChatGPT",
        }

    lines: list[str] = []
    sep = "=" * 78
    lines.append(sep)
    lines.append(header_label)
    lines.append(sep)
    if title:
        lines.append(f"Title : {title}")
    lines.append(f"Source: {source_url}")
    lines.append(f"Turns : {len(messages)}")
    lines.append(sep)
    lines.append("")

    for i, msg in enumerate(messages, 1):
        label = (
            msg.get("label")
            or role_labels.get(msg["role"], msg["role"].upper() or "UNKNOWN")
        )
        if msg.get("model"):
            label = f"{label} ({msg['model']})"
        lines.append(f"--- [{i}] {label} " + "-" * max(0, 60 - len(label)))
        lines.append(wrap_text(msg["text"]))
        lines.append("")

    lines.append(sep)
    lines.append("End of transcript")
    lines.append(sep)
    return "\n".join(lines)


def safe_filename(title: str, fallback: str) -> str:
    name = title or fallback
    name = unicodedata.normalize("NFKD", name)
    name = re.sub(r"[^\w\s-]", "", name, flags=re.UNICODE)
    name = re.sub(r"[\s_]+", "-", name).strip("-.")
    return (name[:80] or fallback)


# ---------------------------------------------------------------------------
# Export pipelines
# ---------------------------------------------------------------------------

def export_chatgpt(url: str, raw_json_out: Optional[Path] = None):
    share_url = normalize_chatgpt_url(url)

    # 1. Try direct JSON API first (fast, avoids SSR 503 timeouts on large chats)
    conversation = fetch_chatgpt_share_api(share_url)
    messages: list[dict] = []
    if conversation:
        if raw_json_out:
            _dump_raw(conversation, raw_json_out)
        messages = extract_messages(conversation)

    # 2. Fallback to HTML parsing (Octane / TurboStream / DOM)
    if not messages:
        html = fetch_share_html(share_url)

        if looks_like_dead_share(html):
            raise RuntimeError(
                "This share link is dead / private ('Can't load shared conversation'). "
                "Open the link in your browser to double-check it still works."
            )

        # 2a. Octane format
        conversation, messages = extract_octane_conversation(html)
        if conversation and raw_json_out:
            _dump_raw(conversation.get("raw") or conversation, raw_json_out)

        # 2b. TurboStream format (ReactRouter)
        if not messages:
            payloads = extract_stream_payloads(html)
            if payloads:
                decoder = parse_stream_rows(payloads)
                root = decoder.decode()
                if raw_json_out:
                    _dump_raw(root, raw_json_out)
                conversation = find_conversation(root)
                if conversation:
                    messages = extract_messages(conversation)

        # 2c. DOM fallback
        if not messages:
            messages = parse_dom_fallback(html)

    if not messages:
        raise RuntimeError(
            "Fetched the page but could not find any conversation messages. "
            "ChatGPT's share-page format may have changed — try re-updating this script."
        )

    return share_url, conversation, messages


def fetch_claude_snapshot_webkit(share_url: str, timeout: float = 25.0) -> Optional[dict]:
    """Fetch Claude share snapshot on macOS using system WebKit (no browser download required)."""
    if sys.platform != "darwin":
        return None
    swift_bin = shutil.which("swift")
    if not swift_bin:
        return None
    m = SHARE_ID_RE.search(share_url)
    if not m:
        return None
    share_id = m.group(1).lower()

    script = f'''import Foundation
import WebKit

class Scraper: NSObject, WKNavigationDelegate {{
    let webView: WKWebView
    let shareId = "{share_id}"
    
    override init() {{
        let config = WKWebViewConfiguration()
        self.webView = WKWebView(frame: .zero, configuration: config)
        self.webView.customUserAgent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
        super.init()
        self.webView.navigationDelegate = self
    }}
    
    func run() {{
        let url = URL(string: "https://claude.ai/share/\\(shareId)")!
        webView.load(URLRequest(url: url))
    }}
    
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {{
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {{
            let js = "try {{ let res = await fetch(\x27/api/chat_snapshots/\x27 + shareId); let data = await res.json(); return JSON.stringify(data); }} catch (e) {{ return JSON.stringify({{error: e.toString()}}); }}"
            self.webView.callAsyncJavaScript(js, arguments: ["shareId": self.shareId], in: nil, in: .page) {{ result in
                switch result {{
                case .success(let val):
                    if let s = val as? String {{ print(s) }}
                case .failure(let err):
                    print("{{\\"error\\": \\"\\(err)\\"}}")
                }}
                exit(0)
            }}
        }}
    }}
}}

let scraper = Scraper()
scraper.run()
RunLoop.main.run(until: Date().addingTimeInterval({int(timeout)}))
exit(1)
'''
    try:
        proc = subprocess.run(
            [swift_bin, "-"],
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout + 5,
        )
        lines = [line.strip() for line in proc.stdout.splitlines() if line.strip().startswith("{")]
        if lines:
            data = json.loads(lines[-1])
            if isinstance(data, dict) and "uuid" in data:
                return data
    except Exception:
        pass
    return None


def _find_chromium_browser() -> Optional[str]:
    """Find an installed Chromium-based browser (Edge, Chrome, or Brave)."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        bases = [
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ]
        rel_paths = (
            Path("Microsoft/Edge/Application/msedge.exe"),
            Path("Google/Chrome/Application/chrome.exe"),
            Path("BraveSoftware/Brave-Browser/Application/brave.exe"),
        )
        for base in bases:
            if base:
                for rel in rel_paths:
                    candidates.append(Path(base) / rel)
        which_names = ("msedge", "chrome", "brave")
    elif sys.platform == "darwin":
        candidates.extend([
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ])
        which_names = ("google-chrome", "chromium", "microsoft-edge")
    else:
        which_names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")

    for path in candidates:
        if path.is_file():
            return str(path)
    for name in which_names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _cdp_ws_connect(ws_url: str) -> socket.socket:
    rest = ws_url[5:]  # strip ws://
    hostport, path = rest.split("/", 1)
    host, port_str = hostport.split(":", 1)
    sock = socket.create_connection((host, int(port_str)), timeout=15.0)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET /{path} HTTP/1.1\r\n"
        f"Host: {hostport}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(req.encode("ascii"))
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("WebSocket handshake failed")
        buf += chunk
    return sock


def _cdp_ws_send_bytes(sock: socket.socket, data: bytes, opcode: int = 0x1) -> None:
    mask = os.urandom(4)
    header = bytearray([0x80 | opcode])
    n = len(data)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)


def _cdp_ws_send(sock: socket.socket, text: str) -> None:
    _cdp_ws_send_bytes(sock, text.encode("utf-8"), opcode=0x1)


def _cdp_ws_recv(sock: socket.socket) -> str:
    def read_exact(k: int) -> bytes:
        out = bytearray()
        while len(out) < k:
            chunk = sock.recv(k - len(out))
            if not chunk:
                raise EOFError("WebSocket closed")
            out.extend(chunk)
        return bytes(out)

    msg_buf = bytearray()
    while True:
        b1, b2 = read_exact(2)
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", read_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", read_exact(8))[0]
        if b2 & 0x80:
            _ = read_exact(4)
        payload = read_exact(length)
        if opcode == 0x8:
            raise EOFError("WebSocket closed by browser")
        if opcode == 0x9:  # Ping -> Pong
            _cdp_ws_send_bytes(sock, payload, opcode=0xA)
            continue
        if opcode == 0xA:  # Pong
            continue
        if opcode in (0x1, 0x0):
            msg_buf.extend(payload)
            if fin:
                return msg_buf.decode("utf-8")


def fetch_claude_snapshot_cdp(share_url: str, timeout: float = 40.0) -> Optional[dict]:
    """Fetch Claude share snapshot using an installed browser (Edge/Chrome/Brave) via CDP.

    Works on Windows, macOS, and Linux without requiring Python or Playwright.
    Respects system proxy settings (e.g., v2rayN) and passes Cloudflare Turnstile.
    """
    browser = _find_chromium_browser()
    if not browser:
        return None
    m = SHARE_ID_RE.search(share_url)
    if not m:
        return None
    share_id = m.group(1).lower()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    tmpdir = tempfile.mkdtemp(prefix="ai_exporter_cdp_")
    cmd = [
        browser,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={tmpdir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--window-size=900,700",
        "--window-position=-2400,-2400",
        share_url,
    ]
    popen_kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(cmd, **popen_kwargs)
    sock: Optional[socket.socket] = None
    try:
        ws_url = None
        for _ in range(40):
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1.0) as resp:
                    targets = json.loads(resp.read())
                for t in targets:
                    if t.get("type") == "page" and "webSocketDebuggerUrl" in t:
                        ws_url = t["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.25)

        if not ws_url:
            return None

        sock = _cdp_ws_connect(ws_url)
        deadline = time.time() + timeout
        msg_id = 0
        js_expr = f"""
        (async () => {{
            try {{
                if (location.href === "about:blank") return JSON.stringify({{pending: "blank"}});
                const res = await fetch("/api/chat_snapshots/{share_id}");
                if (!res.ok) return JSON.stringify({{pending: res.status}});
                const data = await res.json();
                return JSON.stringify(data);
            }} catch (e) {{
                return JSON.stringify({{pending: String(e)}});
            }}
        }})()
        """

        while time.time() < deadline:
            msg_id += 1
            _cdp_ws_send(
                sock,
                json.dumps({
                    "id": msg_id,
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": js_expr,
                        "awaitPromise": True,
                        "returnByValue": True,
                    },
                }),
            )
            while True:
                resp = json.loads(_cdp_ws_recv(sock))
                if resp.get("id") != msg_id:
                    continue
                val = resp.get("result", {}).get("result", {}).get("value", "")
                if val and '"uuid"' in val:
                    data = json.loads(val)
                    if isinstance(data, dict) and "uuid" in data:
                        return data
                break
            time.sleep(1.0)
    except Exception:
        return None
    finally:
        if sock is not None:
            try:
                _cdp_ws_send(sock, json.dumps({"id": 9999, "method": "Browser.close"}))
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        shutil.rmtree(tmpdir, ignore_errors=True)
    return None


def export_claude(url: str, raw_json_out: Optional[Path] = None):
    share_url = normalize_claude_url(url)

    # 1. On macOS, try system WebKit first (pure native, 0 downloads required)
    conversation = fetch_claude_snapshot_webkit(share_url)

    # 2. Try installed Chromium browser (Edge/Chrome/Brave) via pure-Python CDP
    if not conversation:
        conversation = fetch_claude_snapshot_cdp(share_url)

    # 3. Fallback to Playwright if available
    if not conversation:
        if ensure_playwright():
            conversation = fetch_claude_conversation(share_url)
            if not conversation:
                conversation = fetch_claude_snapshot(share_url)

    if not conversation:
        raise RuntimeError(
            "Could not fetch Claude share conversation. Ensure you have internet access, "
            "Edge/Chrome is installed (on Windows), and the share link is public."
        )

    if raw_json_out:
        _dump_raw(conversation, raw_json_out)

    messages = extract_claude_messages(conversation)

    if not messages:
        raise RuntimeError(
            "Could not extract conversation messages from Claude snapshot. "
            "The share link may be invalid or Claude's format may have changed."
        )

    # Check if any files were hidden
    has_hidden_files = False
    for msg in conversation.get("chat_messages") or conversation.get("messages") or []:
        if msg.get("file_count", 0) > 0 and not msg.get("files"):
            has_hidden_files = True
            break

    return share_url, conversation, messages, has_hidden_files


def export_gemini(url: str, raw_json_out: Optional[Path] = None):
    share_url = normalize_gemini_url(url)
    conversation = fetch_gemini_conversation(share_url)
    if raw_json_out:
        _dump_raw(conversation, raw_json_out)
    messages = extract_gemini_messages(conversation)
    if not messages:
        raise RuntimeError("Gemini returned no messages. The public link may be unavailable or Gemini's format may have changed.")
    return share_url, conversation, messages


def export_codex(url: str, raw_json_out: Optional[Path] = None):
    share_url = normalize_codex_url(url)
    thread = fetch_codex_thread(share_url)

    if raw_json_out:
        _dump_raw(thread, raw_json_out)

    messages = extract_codex_messages(thread)

    if not messages:
        raise RuntimeError(
            "Fetched the Codex share but could not find any conversation messages. "
            "The share may be empty, or Codex's format may have changed."
        )

    return share_url, thread, messages


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dump_raw(root, path: Path) -> None:
    def default(o):
        return str(o)

    try:
        path.write_text(json.dumps(root, indent=2, ensure_ascii=False, default=default), encoding="utf-8")
    except TypeError:
        path.write_text(str(root), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export a public ChatGPT, Codex, Claude, or Gemini share link to a plain-text transcript."
    )
    parser.add_argument("url", nargs="?", help="Share URL or bare share id")
    parser.add_argument("-o", "--output", help="Output .txt path (default: auto-named from title)")
    parser.add_argument("--json", dest="json_out", help="Also dump the raw decoded JSON to this path")
    parser.add_argument("--stdout", action="store_true", help="Print transcript to stdout instead of saving")
    parser.add_argument("--service", choices=["chatgpt", "codex", "claude", "gemini"], help="Force service type (auto-detected by default)")
    args = parser.parse_args(argv)
    interactive = not args.url

    while True:
        url = args.url
        service = args.service

        if interactive:
            print("=" * 50)
            print("  AI Share → TXT Exporter")
            print("=" * 50)
            print("\n  Select a service:")
            print("  [1] ChatGPT (including Codex links)")
            print("  [2] Claude")
            print("  [3] Gemini")
            print("  [0] Exit")
            try:
                choice = input("\n  Enter 1, 2, or 3 (0 to exit): ").strip()
            except EOFError:
                return 0
            if choice in ("0", "q", "quit", "exit"):
                return 0
            if choice not in ("1", "2", "3"):
                pasted_service = detect_service(choice)
                if pasted_service == "unknown":
                    print("  Please enter 1, 2, 3, or 0 to exit.\n")
                    continue
                url, service = choice, pasted_service
            else:
                service = {"1": "chatgpt", "2": "claude", "3": "gemini"}[choice]

            if not url:
                prompt = {"chatgpt": "ChatGPT or Codex", "claude": "Claude", "gemini": "Gemini"}.get(service, "AI")
                try:
                    url = input(f"\n  Paste a {prompt} share link (B to go back): ").strip()
                except EOFError:
                    return 0
                if url.lower() in ("b", "back"):
                    print()
                    continue
                if not url:
                    print("  No link entered. Returning to the service menu.\n")
                    continue
                detected = detect_service(url)
                if detected != "unknown":
                    service = detected
        else:
            service = service or detect_service(url)
            if service == "unknown":
                print("Error: Could not detect service from URL.", file=sys.stderr)
                print("Please use --service chatgpt, --service codex, --service claude or --service gemini", file=sys.stderr)
                return 2

        has_hidden_files = False
        status = 1
        try:
            if service == "claude":
                share_url, conversation, messages, has_hidden_files = export_claude(
                    url, args.json_out and Path(args.json_out)
                )
            elif service == "gemini":
                share_url, conversation, messages = export_gemini(
                    url, args.json_out and Path(args.json_out)
                )
            elif service == "codex":
                share_url, conversation, messages = export_codex(
                    url, args.json_out and Path(args.json_out)
                )
            else:
                share_url, conversation, messages = export_chatgpt(
                    url, args.json_out and Path(args.json_out)
                )
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            status = 2
        except RuntimeError as e:
            print(f"Error: {e}", file=sys.stderr)
            status = 3
        except Exception as e:  # noqa: BLE001
            print(f"Unexpected error: {e}", file=sys.stderr)
            status = 1
        else:
            transcript = render_transcript(conversation, messages, share_url, service)
            if args.stdout:
                print(transcript)
            else:
                title = ""
                if isinstance(conversation, dict):
                    title = str(conversation.get("title") or conversation.get("snapshot_name") or "").strip()
                fallback = f"{service}-conversation"
                out_name = safe_filename(title, fallback) + ".txt"
                if args.output:
                    out_path = Path(args.output)
                    if out_path.is_dir() or out_path.suffix.lower() != ".txt":
                        out_path = out_path / out_name
                    elif out_path.name.lower() == "conversation.txt":
                        out_path = out_path.with_name(out_name)
                else:
                    out_path = Path(__file__).parent / "exported chats" / out_name
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(transcript, encoding="utf-8")
                print(f"Saved {len(messages)} messages to: {out_path.resolve()}")

            if has_hidden_files:
                print("\n⚠️  Note: Claude hides pasted files in shared chats. Use Claude's Export Data feature to include them.")
            status = 0

        if not interactive:
            return status

        try:
            again = input("\n  Export another chat? [Y/n]: ").strip().lower()
        except EOFError:
            return status
        if again in ("n", "no", "q", "quit", "exit"):
            return status
        print()


if __name__ == "__main__":
    sys.exit(main())
