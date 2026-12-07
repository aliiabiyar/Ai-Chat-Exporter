#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Modern themed Tkinter desktop interface for the share transcript exporter."""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading


def _maybe_reexec_modern_tk() -> None:
    """On macOS, avoid Apple's deprecated Tk 8.5 if a newer Homebrew/Python Tk is available."""
    if (
        sys.platform != "darwin"
        or getattr(sys, "frozen", False)
        or os.environ.get("_AI_EXPORTER_REEXEC") == "1"
    ):
        return
    if not (sys.executable.startswith("/usr/") or sys.executable.startswith("/Library/Developer/")):
        return

    candidates: list[str] = []
    for name in ("python3.14", "python3.13", "python3.12", "python3.11", "python3"):
        for prefix in ("/opt/homebrew/bin", "/usr/local/bin"):
            p = os.path.join(prefix, name)
            if os.path.isfile(p) and os.access(p, os.X_OK) and p not in candidates:
                candidates.append(p)
        w = shutil.which(name)
        if w and w not in candidates and not w.startswith("/usr/") and not w.startswith("/Library/Developer/"):
            candidates.append(w)

    for cand in candidates:
        try:
            res = subprocess.run(
                [cand, "-c", "import tkinter; assert tkinter.TkVersion >= 8.6"],
                capture_output=True,
                timeout=3,
            )
            if res.returncode == 0:
                os.environ["_AI_EXPORTER_REEXEC"] = "1"
                os.execv(cand, [cand, *sys.argv])
        except Exception:
            continue


_maybe_reexec_modern_tk()

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from chatgpt_share_to_txt import (
    detect_service,
    export_chatgpt,
    export_claude,
    export_codex,
    export_gemini,
    render_transcript,
    safe_filename,
    set_install_progress_callback,
)


APP_NAME = "AI Chat Exporter"
WINDOW_TITLE = "AI Chat Exporter"

DONATION_NETWORKS = [
    ("USDT (TRC20)", "qr_usdt_trc20.png", "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx"),
    ("USDT (BEP20)", "qr_usdt_bep20.png", "0xaA2569c66Dc36eED20B6bc4e96912194a0829639"),
    ("Tron", "qr_tron.png", "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx"),
    ("BTC (BTC)", "qr_btc.png", "bc1q46gca262eu24wg7frym0ush4su0xpf85rk24yg"),
]


def _resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def is_dark_mode() -> bool:
    """Detect if macOS or Windows is currently in Dark Mode."""
    if sys.platform == "darwin":
        try:
            cmd = ["defaults", "read", "-g", "AppleInterfaceStyle"]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=1)
            return res.stdout.strip().lower() == "dark"
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
        except Exception:
            pass
    return False


def get_theme_colors(dark: bool) -> dict[str, str]:
    if dark:
        return {
            "bg": "#1e1e1e",
            "card_bg": "#2d2d30",
            "fg": "#f0f0f0",
            "fg_muted": "#a0a0a0",
            "fg_placeholder": "#707070",
            "input_bg": "#3c3c3c",
            "input_fg": "#ffffff",
            "input_border": "#555555",
            "input_border_focus": "#4da6ff",
            "btn_primary_bg": "#2a7de1",
            "btn_primary_fg": "#ffffff",
            "btn_primary_active": "#1a5eb8",
            "btn_secondary_bg": "#404040",
            "btn_secondary_fg": "#e0e0e0",
            "btn_secondary_active": "#505050",
            "menu_bg": "#2d2d30",
            "menu_fg": "#f0f0f0",
            "menu_active_bg": "#2a7de1",
            "menu_active_fg": "#ffffff",
            "divider": "#404040",
            "select_bg": "#4da6ff",
        }
    return {
        "bg": "#f0f0f0",
        "card_bg": "#ffffff",
        "fg": "#1a1a1a",
        "fg_muted": "#666666",
        "fg_placeholder": "#999999",
        "input_bg": "#ffffff",
        "input_fg": "#1a1a1a",
        "input_border": "#cccccc",
        "input_border_focus": "#2a7de1",
        "btn_primary_bg": "#2a7de1",
        "btn_primary_fg": "#ffffff",
        "btn_primary_active": "#1a5eb8",
        "btn_secondary_bg": "#e0e0e0",
        "btn_secondary_fg": "#1a1a1a",
        "btn_secondary_active": "#cccccc",
        "menu_bg": "#ffffff",
        "menu_fg": "#1a1a1a",
        "menu_active_bg": "#2a7de1",
        "menu_active_fg": "#ffffff",
        "divider": "#d0d0d0",
        "select_bg": "#2a7de1",
    }


def default_output_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path.home() / "Documents" / APP_NAME
    else:
        base = Path(__file__).parent
    return base / "exported chats" / "conversation.txt"


class ExporterApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.minsize(640, 480)
        self.root.geometry("740x520")

        self.dark = is_dark_mode()
        self.colors = get_theme_colors(self.dark)

        self.service_var = tk.StringVar(value="ChatGPT / Codex")
        self.url_var = tk.StringVar()
        self.url_placeholder = "https://chatgpt.com/share/…"
        self.output_var = tk.StringVar(value=str(default_output_path()))
        self.status_var = tk.StringVar(value="Paste a public share link to get started.")
        self.events: queue.Queue[tuple] = queue.Queue()

        self._setup_ttk_style()
        self._build_ui()
        self.root.after(120, self._process_events)

    def _setup_ttk_style(self) -> None:
        """Configure ttk styles using 'clam' theme for full color control."""
        c = self.colors
        style = ttk.Style()
        style.theme_use("clam")

        # TCombobox style
        style.configure(
            "Custom.TCombobox",
            fieldbackground=c["input_bg"],
            background=c["btn_secondary_bg"],
            foreground=c["input_fg"],
            bordercolor=c["input_border"],
            lightcolor=c["input_bg"],
            darkcolor=c["input_bg"],
            selectbackground=c["select_bg"],
            selectforeground=c["btn_primary_fg"],
            arrowcolor=c["fg"],
            padding=(10, 8),
        )
        style.map(
            "Custom.TCombobox",
            fieldbackground=[("readonly", c["input_bg"])],
            foreground=[("readonly", c["input_fg"])],
            bordercolor=[("focus", c["input_border_focus"])],
        )

        # TEntry style
        style.configure(
            "Custom.TEntry",
            fieldbackground=c["input_bg"],
            foreground=c["input_fg"],
            bordercolor=c["input_border"],
            lightcolor=c["input_bg"],
            darkcolor=c["input_bg"],
            selectbackground=c["select_bg"],
            selectforeground=c["btn_primary_fg"],
            insertcolor=c["input_fg"],
            padding=(10, 8),
        )
        style.map(
            "Custom.TEntry",
            bordercolor=[("focus", c["input_border_focus"])],
        )

        # TButton styles
        style.configure(
            "Primary.TButton",
            background=c["btn_primary_bg"],
            foreground=c["btn_primary_fg"],
            bordercolor=c["btn_primary_bg"],
            lightcolor=c["btn_primary_bg"],
            darkcolor=c["btn_primary_bg"],
            padding=(20, 10),
            font=("TkDefaultFont", 12, "bold"),
        )
        style.map(
            "Primary.TButton",
            background=[("active", c["btn_primary_active"]), ("disabled", c["divider"])],
            foreground=[("disabled", c["fg_muted"])],
        )

        style.configure(
            "Secondary.TButton",
            background=c["btn_secondary_bg"],
            foreground=c["btn_secondary_fg"],
            bordercolor=c["input_border"],
            lightcolor=c["btn_secondary_bg"],
            darkcolor=c["btn_secondary_bg"],
            padding=(14, 8),
            font=("TkDefaultFont", 11),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", c["btn_secondary_active"]), ("disabled", c["divider"])],
            foreground=[("disabled", c["fg_muted"])],
        )

        # TLabel
        style.configure(
            "Title.TLabel",
            background=c["bg"],
            foreground=c["fg"],
            font=("TkDefaultFont", 20, "bold"),
        )
        style.configure(
            "Subtitle.TLabel",
            background=c["bg"],
            foreground=c["fg_muted"],
            font=("TkDefaultFont", 11),
        )
        style.configure(
            "Field.TLabel",
            background=c["bg"],
            foreground=c["fg"],
            font=("TkDefaultFont", 12, "bold"),
        )
        style.configure(
            "Status.TLabel",
            background=c["bg"],
            foreground=c["fg"],
            font=("TkDefaultFont", 11),
        )
        style.configure(
            "Footer.TLabel",
            background=c["bg"],
            foreground=c["fg_muted"],
            font=("TkDefaultFont", 10),
        )

        # TFrame
        style.configure("Main.TFrame", background=c["bg"])

        # Progressbar
        style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor=c["card_bg"],
            background=c["btn_primary_bg"],
            bordercolor=c["input_border"],
            lightcolor=c["btn_primary_bg"],
            darkcolor=c["btn_primary_active"],
        )

        # Combobox dropdown listbox
        self.root.option_add("*TCombobox*Listbox.background", c["menu_bg"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["menu_fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["menu_active_bg"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", c["menu_active_fg"])
        self.root.option_add("*TCombobox*Listbox.font", ("TkDefaultFont", 11))

    def _build_ui(self) -> None:
        c = self.colors
        self.root.configure(background=c["bg"])

        # Main container
        container = ttk.Frame(self.root, style="Main.TFrame", padding=(30, 24))
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)

        # Title + Donate button
        ttk.Label(
            container, text="AI Chat Exporter", style="Title.TLabel"
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))

        self.donate_button = ttk.Button(
            container,
            text="☕ Buy me a coffee",
            command=self._open_donate_dialog,
            style="Secondary.TButton",
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.donate_button.grid(row=0, column=2, sticky="e", pady=(0, 4))

        # Subtitle
        ttk.Label(
            container,
            text="Export public chats from ChatGPT, Claude, and Gemini into clean text files.",
            style="Subtitle.TLabel",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 24))

        # --- Service Row ---
        ttk.Label(container, text="Service", style="Field.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 16), pady=10
        )

        self.service_box = ttk.Combobox(
            container,
            textvariable=self.service_var,
            values=["ChatGPT / Codex", "Claude", "Gemini"],
            state="readonly",
            style="Custom.TCombobox",
            font=("TkDefaultFont", 11),
        )
        self.service_box.grid(row=2, column=1, columnspan=2, sticky="ew", pady=10)

        # --- Share Link Row ---
        ttk.Label(container, text="Share link", style="Field.TLabel").grid(
            row=3, column=0, sticky="w", padx=(0, 16), pady=10
        )

        self.url_entry = ttk.Entry(
            container,
            textvariable=self.url_var,
            style="Custom.TEntry",
            font=("TkDefaultFont", 11),
        )
        self.url_entry.grid(row=3, column=1, columnspan=2, sticky="ew", pady=10)

        self._refresh_link_placeholder()
        self.url_entry.bind("<FocusIn>", self._on_url_focus_in)
        self.url_entry.bind("<FocusOut>", self._on_url_focus_out)
        self.url_var.trace_add("write", self._on_url_changed)
        self.service_var.trace_add("write", lambda *_: self._refresh_link_placeholder())
        self._attach_context_menu(self.url_entry, is_url=True)

        # --- Save Output As Row ---
        ttk.Label(container, text="Save as", style="Field.TLabel").grid(
            row=4, column=0, sticky="w", padx=(0, 16), pady=10
        )

        self.output_entry = ttk.Entry(
            container,
            textvariable=self.output_var,
            style="Custom.TEntry",
            font=("TkDefaultFont", 11),
        )
        self.output_entry.grid(row=4, column=1, sticky="ew", pady=10)
        self._attach_context_menu(self.output_entry, is_url=False)

        self.browse_button = ttk.Button(
            container,
            text="Browse…",
            command=self._browse_output,
            style="Secondary.TButton",
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.browse_button.grid(row=4, column=2, sticky="e", padx=(10, 0), pady=10)

        # --- Action Button Row ---
        self.export_button = ttk.Button(
            container,
            text="Export chat",
            command=self._start_export,
            style="Primary.TButton",
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.export_button.grid(row=5, column=1, sticky="w", pady=(20, 12))

        # --- Progress Frame ---
        self.progress_frame = ttk.Frame(container, style="Main.TFrame")
        self.progress_frame.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        self.progress_frame.columnconfigure(0, weight=1)

        self.progress_title = ttk.Label(
            self.progress_frame, text="", style="Status.TLabel"
        )
        self.progress_title.grid(row=0, column=0, sticky="ew")

        self.progress_bar = ttk.Progressbar(
            self.progress_frame,
            mode="determinate",
            maximum=100,
            style="Custom.Horizontal.TProgressbar",
        )
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(6, 4))

        self.progress_details = ttk.Label(
            self.progress_frame, text="", style="Footer.TLabel"
        )
        self.progress_details.grid(row=2, column=0, sticky="ew")
        self.progress_frame.grid_remove()

        # --- Divider ---
        ttk.Separator(container, orient="horizontal").grid(
            row=7, column=0, columnspan=3, sticky="ew", pady=(16, 14)
        )

        # --- Status Label ---
        self.status_label = ttk.Label(
            container,
            textvariable=self.status_var,
            wraplength=640,
            justify="left",
            anchor="w",
            style="Status.TLabel",
        )
        self.status_label.grid(row=8, column=0, columnspan=3, sticky="ew")

        # --- Footer Note ---
        ttk.Label(
            container,
            text="Supports ChatGPT, Codex, Claude, and Gemini public share links without external dependencies.",
            wraplength=640,
            justify="left",
            anchor="w",
            style="Footer.TLabel",
        ).grid(row=9, column=0, columnspan=3, sticky="ew", pady=(18, 0))

        self.root.bind("<Return>", lambda _event: self._start_export())
        self.url_entry.focus_set()

    def _open_donate_dialog(self) -> None:
        c = self.colors
        win = tk.Toplevel(self.root)
        win.title("Buy me a coffee")
        win.configure(background=c["bg"])
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        frame = ttk.Frame(win, style="Main.TFrame", padding=(24, 20))
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame, text="☕ Buy me a coffee", style="Title.TLabel"
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text="Select a network below to scan the QR code or copy the wallet address.",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(4, 16))

        btn_row = ttk.Frame(frame, style="Main.TFrame")
        btn_row.pack(fill="x", pady=(0, 16))

        qr_container = tk.Frame(frame, background="#ffffff", padx=12, pady=12)
        qr_container.pack(pady=(0, 14))
        qr_label = tk.Label(qr_container, background="#ffffff")
        qr_label.pack()

        addr_var = tk.StringVar()
        addr_entry = ttk.Entry(
            frame,
            textvariable=addr_var,
            style="Custom.TEntry",
            font=("TkFixedFont", 10),
            width=48,
            state="readonly",
        )
        addr_entry.pack(fill="x", pady=(0, 10))

        copy_btn = ttk.Button(
            frame,
            text="Copy Wallet Address",
            style="Primary.TButton",
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        copy_btn.pack(pady=(0, 8))

        note_var = tk.StringVar()
        ttk.Label(frame, textvariable=note_var, style="Footer.TLabel").pack()

        self._qr_photo_cache: dict[str, tk.PhotoImage] = getattr(self, "_qr_photo_cache", {})
        net_buttons: list[tuple[str, ttk.Button]] = []

        def select_network(net_name: str, filename: str, address: str) -> None:
            for name, b in net_buttons:
                b.configure(style="Primary.TButton" if name == net_name else "Secondary.TButton")

            qr_path = _resource_path("assets", "qr", filename)
            if qr_path.exists():
                if filename not in self._qr_photo_cache:
                    self._qr_photo_cache[filename] = tk.PhotoImage(file=str(qr_path)).subsample(2, 2)
                photo = self._qr_photo_cache[filename]
                qr_label.configure(image=photo, text="")
                qr_label.image = photo
            else:
                qr_label.configure(image="", text=f"QR unavailable\n({filename})", foreground="#111111")

            addr_var.set(address)
            note_var.set(f"Please send only via the {net_name} network.")
            copy_btn.configure(text="Copy Wallet Address")

        def copy_address() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(addr_var.get())
            copy_btn.configure(text="✓ Copied!")
            win.after(1800, lambda: copy_btn.winfo_exists() and copy_btn.configure(text="Copy Wallet Address"))

        copy_btn.configure(command=copy_address)

        for idx, (net_name, filename, address) in enumerate(DONATION_NETWORKS):
            btn = ttk.Button(
                btn_row,
                text=net_name,
                style="Secondary.TButton",
                command=lambda n=net_name, f=filename, a=address: select_network(n, f, a),
                cursor="pointinghand" if sys.platform == "darwin" else "hand2",
            )
            btn.pack(side="left", expand=True, fill="x", padx=(0 if idx == 0 else 6, 0))
            net_buttons.append((net_name, btn))

        select_network(*DONATION_NETWORKS[0])

    def _attach_context_menu(self, widget: ttk.Entry, is_url: bool = False) -> None:
        c = self.colors
        menu = tk.Menu(
            self.root,
            tearoff=0,
            background=c["menu_bg"],
            foreground=c["menu_fg"],
            activebackground=c["menu_active_bg"],
            activeforeground=c["menu_active_fg"],
        )

        def do_cut() -> None:
            widget.focus_set()
            widget.event_generate("<<Cut>>")

        def do_copy() -> None:
            widget.focus_set()
            widget.event_generate("<<Copy>>")

        def do_paste() -> None:
            widget.focus_set()
            if is_url and self.url_var.get() == self.url_placeholder:
                self.url_var.set("")
                self.url_entry.configure(foreground=self.colors["input_fg"])
            widget.event_generate("<<Paste>>")

        def do_select_all() -> None:
            widget.focus_set()
            widget.select_range(0, "end")
            widget.icursor("end")

        menu.add_command(label="Cut", command=do_cut)
        menu.add_command(label="Copy", command=do_copy)
        menu.add_command(label="Paste", command=do_paste)
        menu.add_separator()
        menu.add_command(label="Select All", command=do_select_all)

        def show_menu(event) -> None:
            widget.focus_set()
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", show_menu)
        if sys.platform == "darwin":
            widget.bind("<Button-2>", show_menu)
            widget.bind("<Control-Button-1>", show_menu)

    def _on_url_focus_in(self, _event=None) -> None:
        if self.url_var.get() == self.url_placeholder:
            self.url_var.set("")
            self.url_entry.configure(foreground=self.colors["input_fg"])

    def _on_url_focus_out(self, _event=None) -> None:
        if not self.url_var.get().strip():
            self.url_var.set(self.url_placeholder)
            self.url_entry.configure(foreground=self.colors["fg_placeholder"])

    def _on_url_changed(self, *_) -> None:
        text = self.url_var.get().strip()
        if not text or text == self.url_placeholder:
            return
        detected = detect_service(text)
        if detected != "unknown":
            mapping = {
                "chatgpt": "ChatGPT / Codex",
                "codex": "ChatGPT / Codex",
                "claude": "Claude",
                "gemini": "Gemini",
            }
            if detected in mapping and self.service_var.get() != mapping[detected]:
                self.service_var.set(mapping[detected])

    def _refresh_link_placeholder(self) -> None:
        placeholders = {
            "ChatGPT / Codex": "https://chatgpt.com/share/…",
            "Claude": "https://claude.ai/share/…",
            "Gemini": "https://share.gemini.google/…",
        }
        self.url_placeholder = placeholders.get(self.service_var.get(), placeholders["ChatGPT / Codex"])
        current = self.url_var.get()
        if not current or current in placeholders.values():
            self.url_var.set(self.url_placeholder)
            self.url_entry.configure(foreground=self.colors["fg_placeholder"])

    def _browse_output(self) -> None:
        current = Path(self.output_var.get()).expanduser()
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Choose where to save the transcript",
            initialdir=str(current.parent if current.parent.exists() else Path.home()),
            initialfile=current.name or "conversation.txt",
            defaultextension=".txt",
            filetypes=(("Text files", "*.txt"), ("All files", "*.*")),
        )
        if selected:
            self.output_var.set(selected)

    def _start_export(self) -> None:
        url = self.url_var.get().strip()
        if url == self.url_placeholder:
            url = ""
        output = self.output_var.get().strip()
        if not url:
            messagebox.showwarning("Share link required", "Paste a ChatGPT, Codex, Claude, or Gemini share link.", parent=self.root)
            self.url_entry.focus_set()
            return
        if not output:
            messagebox.showwarning("Save location required", "Choose the output file path.", parent=self.root)
            return

        detected = detect_service(url)
        if detected == "unknown":
            messagebox.showerror("Unsupported link", "This does not look like a supported ChatGPT, Codex, Claude, or Gemini share link.", parent=self.root)
            return

        # Auto-match service
        mapping = {"chatgpt": "ChatGPT / Codex", "codex": "ChatGPT / Codex", "claude": "Claude", "gemini": "Gemini"}
        if detected in mapping:
            self.service_var.set(mapping[detected])

        dest_path = Path(output).expanduser()
        if dest_path.name.lower() != "conversation.txt" and dest_path.exists() and not messagebox.askyesno(
            "Replace existing file?",
            f"This file already exists:\n{dest_path}\n\nReplace it?",
            parent=self.root,
        ):
            return

        self._set_busy(True, "Exporting conversation…")
        threading.Thread(target=self._export_worker, args=(url, output, detected), daemon=True).start()

    def _export_worker(self, url: str, output: str, service: str) -> None:
        set_install_progress_callback(
            lambda progress: self.events.put(("install_progress", progress))
        )
        try:
            hidden_files = False
            if service == "claude":
                share_url, conversation, messages, hidden_files = export_claude(url)
            elif service == "codex":
                share_url, conversation, messages = export_codex(url)
            elif service == "gemini":
                share_url, conversation, messages = export_gemini(url)
            else:
                share_url, conversation, messages = export_chatgpt(url)

            transcript = render_transcript(conversation, messages, share_url, service)
            destination = Path(output).expanduser()
            if destination.name.lower() == "conversation.txt":
                title = ""
                if isinstance(conversation, dict):
                    title = str(conversation.get("title") or conversation.get("snapshot_name") or "").strip()
                destination = destination.with_name(
                    safe_filename(title, f"{service}-conversation") + ".txt"
                )
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(transcript, encoding="utf-8")
            self.events.put(("success", str(destination), len(messages), hidden_files))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            set_install_progress_callback(None)

    def _set_busy(self, busy: bool, status: str) -> None:
        state = "disabled" if busy else "normal"
        # ttk widgets use state() method differently
        if busy:
            self.export_button.state(["disabled"])
            self.browse_button.state(["disabled"])
            self.service_box.state(["disabled"])
            self.url_entry.state(["disabled"])
            self.output_entry.state(["disabled"])
        else:
            self.export_button.state(["!disabled"])
            self.browse_button.state(["!disabled"])
            self.service_box.state(["!disabled", "readonly"])
            self.url_entry.state(["!disabled"])
            self.output_entry.state(["!disabled"])

        self.status_var.set(status)
        self.export_button.configure(text="Exporting…" if busy else "Export chat")
        if not busy:
            self.progress_bar.stop()
            self.progress_frame.grid_remove()

    def _process_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "install_progress":
                    self._update_install_progress(event[1])
                elif event[0] == "success":
                    _, path, count, hidden_files = event
                    message = f"✅ Export complete: {count} messages saved to:\n{path}"
                    if hidden_files:
                        message += "\n⚠️ Claude hides some pasted files in shared chats."
                    self._set_busy(False, message)
                    self.url_var.set("")
                    self.url_entry.focus_set()
                else:
                    self._set_busy(False, f"❌ Export failed: {event[1]}")
                    messagebox.showerror("Export failed", event[1], parent=self.root)
        except queue.Empty:
            pass
        self.root.after(120, self._process_events)

    def _update_install_progress(self, progress: dict) -> None:
        if progress.get("kind") == "complete":
            self.progress_bar.stop()
            self.progress_frame.grid_remove()
            return

        self.progress_frame.grid()
        label = progress.get("label", "Preparing support…")
        self.progress_title.configure(text=label)
        total = int(progress.get("total") or 0)
        downloaded = int(progress.get("downloaded") or 0)
        if total > 0:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", maximum=total, value=downloaded)
            speed = int(progress.get("speed") or 0)
            eta = progress.get("eta")
            detail = f"{self._format_size(downloaded)} of {self._format_size(total)}"
            if speed > 0:
                detail += f"  ·  {self._format_size(speed)}/s"
            if eta is not None:
                detail += f"  ·  about {self._format_duration(int(eta))} left"
            self.progress_details.configure(text=detail)
        else:
            self.progress_bar.configure(mode="indeterminate")
            self.progress_bar.start(10)
            self.progress_details.configure(text="Connecting…")

    @staticmethod
    def _format_size(size: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1000 or unit == "GB":
                return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
            size /= 1000
        return f"{size:.1f} GB"

    @staticmethod
    def _format_duration(seconds: int) -> str:
        minutes, seconds = divmod(seconds, 60)
        return f"{minutes}m {seconds}s" if minutes else f"{seconds}s"


def main() -> None:
    root = tk.Tk()
    ExporterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
