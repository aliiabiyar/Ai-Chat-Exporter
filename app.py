#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Modern desktop interface for AI Chat Exporter (matches macOS SwiftUI design)."""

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

PALETTE = {
    "canvas": "#0e1117",
    "sidebar": "#13161d",
    "surface": "#181c25",
    "raised": "#20242e",
    "raised_hover": "#282d3a",
    "line": "#262b38",
    "text": "#ffffff",
    "muted": "#99a3b8",
    "muted_dim": "#6e778c",
    "accent": "#8c7afa",
    "accent_hover": "#7a67f0",
    "accent_soft": "#242042",
    "cyan": "#59d1e3",
    "gold": "#f7b347",
    "gold_soft": "#2b2318",
    "orange": "#f59e0b",
    "green": "#19c37d",
    "menu_bg": "#1c202b",
    "menu_fg": "#ffffff",
}

SERVICES = [
    {
        "id": "ChatGPT / Codex",
        "title": "ChatGPT / Codex",
        "subtitle": "chatgpt.com/share",
        "logo": "logo_chatgpt.png",
        "placeholder": "https://chatgpt.com/share/…",
    },
    {
        "id": "Claude",
        "title": "Claude",
        "subtitle": "claude.ai/share",
        "logo": "logo_claude.png",
        "placeholder": "https://claude.ai/share/…",
    },
    {
        "id": "Gemini",
        "title": "Gemini",
        "subtitle": "share.gemini.google",
        "logo": "logo_gemini.png",
        "placeholder": "https://share.gemini.google/…",
    },
]

DONATION_NETWORKS = [
    {
        "name": "USDT (TRC20)",
        "qr": "qr_usdt_trc20.png",
        "address": "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx",
        "color": "#26c794",
        "soft": "#162b26",
    },
    {
        "name": "USDT (BEP20)",
        "qr": "qr_usdt_bep20.png",
        "address": "0xaA2569c66Dc36eED20B6bc4e96912194a0829639",
        "color": "#f2ba2e",
        "soft": "#2b2517",
    },
    {
        "name": "Tron",
        "qr": "qr_tron.png",
        "address": "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx",
        "color": "#eb404d",
        "soft": "#2b191d",
    },
    {
        "name": "BTC (BTC)",
        "qr": "qr_btc.png",
        "address": "bc1q46gca262eu24wg7frym0ush4su0xpf85rk24yg",
        "color": "#f7941a",
        "soft": "#2b2116",
    },
]


def _resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def default_output_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path.home() / "Documents" / APP_NAME
    else:
        base = Path(__file__).parent
    return base / "exported chats"


def _bind_click_recursive(widget: tk.Widget, callback) -> None:
    widget.bind("<Button-1>", lambda _e: callback())
    for child in widget.winfo_children():
        _bind_click_recursive(child, callback)


class ExporterApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.geometry("920x640")
        self.root.minsize(780, 560)
        self.root.configure(background=PALETTE["canvas"])

        self._photo_refs: dict[str, tk.PhotoImage] = {}
        self._apply_window_icon()

        self.active_tab = "export"
        self.service_var = tk.StringVar(value="ChatGPT / Codex")
        self.url_var = tk.StringVar()
        self.url_placeholder = "https://chatgpt.com/share/…"
        self.output_var = tk.StringVar(value=str(default_output_path()))
        self.status_var = tk.StringVar(value="Paste a public share link to get started.")
        self.is_error = False
        self.is_busy = False
        self.events: queue.Queue[tuple] = queue.Queue()

        self.selected_network = DONATION_NETWORKS[0]["name"]
        self.donate_addr_var = tk.StringVar(value=DONATION_NETWORKS[0]["address"])
        self.donate_note_var = tk.StringVar()

        self._setup_ttk_style()
        self._build_ui()
        self.root.after(120, self._process_events)

    def _apply_window_icon(self) -> None:
        png_path = _resource_path("assets", "AppIcon.png")
        if png_path.exists():
            try:
                icon_img = tk.PhotoImage(file=str(png_path))
                self._photo_refs["app_icon"] = icon_img
                self.root.iconphoto(True, icon_img)
            except Exception:
                pass
        if sys.platform == "win32":
            ico_path = _resource_path("assets", "AppIcon.ico")
            if ico_path.exists():
                try:
                    self.root.iconbitmap(str(ico_path))
                except Exception:
                    pass

    def _load_png(self, key: str, path: Path, subsample: int = 1) -> tk.PhotoImage | None:
        if key in self._photo_refs:
            return self._photo_refs[key]
        if not path.exists():
            return None
        try:
            img = tk.PhotoImage(file=str(path))
            if subsample > 1:
                img = img.subsample(subsample, subsample)
            self._photo_refs[key] = img
            return img
        except Exception:
            return None

    def _setup_ttk_style(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor=PALETTE["raised"],
            background=PALETTE["accent"],
            bordercolor=PALETTE["line"],
            lightcolor=PALETTE["accent"],
            darkcolor=PALETTE["accent"],
        )

    def _build_ui(self) -> None:
        p = PALETTE
        shell = tk.Frame(self.root, background=p["canvas"])
        shell.pack(fill="both", expand=True)

        # --- Left Sidebar ---
        self.sidebar = tk.Frame(shell, background=p["sidebar"], width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        # Vertical 1px divider
        tk.Frame(shell, background=p["line"], width=1).pack(side="left", fill="y")

        # --- Right Content Host ---
        self.content_host = tk.Frame(shell, background=p["canvas"])
        self.content_host.pack(side="left", fill="both", expand=True)

        self.export_view = tk.Frame(self.content_host, background=p["canvas"])
        self.donate_view = tk.Frame(self.content_host, background=p["canvas"])

        self._build_export_view(self.export_view)
        self._build_donate_view(self.donate_view)

        self._switch_tab("export")
        self.root.bind("<Return>", lambda _e: self._start_export() if self.active_tab == "export" else None)

    def _build_sidebar(self) -> None:
        p = PALETTE

        # Header brand badge
        brand = tk.Frame(self.sidebar, background=p["sidebar"])
        brand.pack(fill="x", padx=18, pady=(22, 32))

        app_badge = self._load_png("sidebar_icon", _resource_path("assets", "AppIcon.png"), subsample=7)
        if app_badge is not None:
            tk.Label(brand, image=app_badge, background=p["sidebar"]).pack(side="left", padx=(0, 10))
        else:
            badge = tk.Frame(brand, background=p["accent_soft"], width=36, height=36)
            badge.pack(side="left", padx=(0, 10))
            badge.pack_propagate(False)
            tk.Label(badge, text="⬇", foreground=p["accent"], background=p["accent_soft"], font=("TkDefaultFont", 14, "bold")).pack(expand=True)

        title_col = tk.Frame(brand, background=p["sidebar"])
        title_col.pack(side="left", fill="x")
        tk.Label(title_col, text="AI Chat Exporter", foreground=p["text"], background=p["sidebar"], font=("TkDefaultFont", 11, "bold"), anchor="w").pack(anchor="w")
        tk.Label(title_col, text="TRANSCRIPTS", foreground=p["muted"], background=p["sidebar"], font=("TkDefaultFont", 8, "bold"), anchor="w").pack(anchor="w")

        tk.Label(
            self.sidebar,
            text="WORKSPACE",
            foreground=p["muted_dim"],
            background=p["sidebar"],
            font=("TkDefaultFont", 8, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 8))

        self.nav_buttons: dict[str, tuple[tk.Frame, tk.Frame, tk.Label, tk.Label]] = {}
        self._create_nav_item("export", "⬇", "Export chat", p["accent"])
        self._create_nav_item("donate", "☕", "Buy me a coffee", p["gold"])

        tk.Frame(self.sidebar, background=p["sidebar"]).pack(fill="both", expand=True)

        # Ready indicator
        footer = tk.Frame(self.sidebar, background=p["sidebar"])
        footer.pack(fill="x", padx=20, pady=(0, 18))
        tk.Label(footer, text="●", foreground=p["cyan"], background=p["sidebar"], font=("TkDefaultFont", 9)).pack(side="left", padx=(0, 7))
        tk.Label(footer, text="Ready to export", foreground=p["muted"], background=p["sidebar"], font=("TkDefaultFont", 10)).pack(side="left")

    def _create_nav_item(self, tab_id: str, icon_char: str, label_text: str, accent: str) -> None:
        p = PALETTE
        row = tk.Frame(self.sidebar, background=p["sidebar"], cursor="pointinghand" if sys.platform == "darwin" else "hand2")
        row.pack(fill="x", padx=12, pady=3)

        strip = tk.Frame(row, background=p["sidebar"], width=3, height=20)
        strip.pack(side="left", padx=(2, 8), pady=8)
        strip.pack_propagate(False)

        icon_lbl = tk.Label(row, text=icon_char, foreground=p["muted"], background=p["sidebar"], font=("TkDefaultFont", 11))
        icon_lbl.pack(side="left", padx=(0, 8), pady=8)

        text_lbl = tk.Label(row, text=label_text, foreground=p["muted"], background=p["sidebar"], font=("TkDefaultFont", 10, "bold"))
        text_lbl.pack(side="left", pady=8)

        self.nav_buttons[tab_id] = (row, strip, icon_lbl, text_lbl)
        _bind_click_recursive(row, lambda t=tab_id: self._switch_tab(t))

    def _switch_tab(self, tab_id: str) -> None:
        self.active_tab = tab_id
        p = PALETTE
        accents = {"export": (p["accent"], p["accent_soft"]), "donate": (p["gold"], p["gold_soft"])}

        for tid, (row, strip, icon_lbl, text_lbl) in self.nav_buttons.items():
            selected = tid == tab_id
            acc, soft = accents[tid]
            bg = soft if selected else p["sidebar"]
            row.configure(background=bg)
            strip.configure(background=acc if selected else bg)
            icon_lbl.configure(background=bg, foreground=acc if selected else p["muted"])
            text_lbl.configure(background=bg, foreground=p["text"] if selected else p["muted"])

        if tab_id == "export":
            self.donate_view.pack_forget()
            self.export_view.pack(fill="both", expand=True)
            self.url_entry.focus_set()
        else:
            self.export_view.pack_forget()
            self.donate_view.pack(fill="both", expand=True)
            self._select_network(self.selected_network)

    def _build_export_view(self, parent: tk.Frame) -> None:
        p = PALETTE
        inner = tk.Frame(parent, background=p["canvas"])
        inner.pack(fill="both", expand=True, padx=32, pady=30)

        tk.Label(
            inner,
            text="Save a conversation",
            foreground=p["text"],
            background=p["canvas"],
            font=("TkDefaultFont", 22, "bold"),
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            inner,
            text="Turn a public AI chat into a text file.",
            foreground=p["muted"],
            background=p["canvas"],
            font=("TkDefaultFont", 11),
            anchor="w",
        ).pack(anchor="w", pady=(4, 22))

        # Main surface card
        card_border = tk.Frame(inner, background=p["line"], padx=1, pady=1)
        card_border.pack(fill="x")
        card = tk.Frame(card_border, background=p["surface"], padx=20, pady=20)
        card.pack(fill="x")

        # --- SERVICE ROW ---
        self._field_header(card, "SERVICE", "Choose the source").pack(fill="x", pady=(0, 8))
        cards_row = tk.Frame(card, background=p["surface"])
        cards_row.pack(fill="x", pady=(0, 18))

        self.service_cards: dict[str, dict] = {}
        for idx, svc in enumerate(SERVICES):
            cards_row.columnconfigure(idx, weight=1, uniform="svc")
            border = tk.Frame(
                cards_row,
                background=p["line"],
                padx=1,
                pady=1,
                cursor="pointinghand" if sys.platform == "darwin" else "hand2",
            )
            border.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))

            body = tk.Frame(border, background=p["raised"], padx=10, pady=10)
            body.pack(fill="both", expand=True)

            logo_box = tk.Frame(body, background=p["canvas"], width=32, height=32)
            logo_box.pack(side="left", padx=(0, 10))
            logo_box.pack_propagate(False)

            logo_img = self._load_png(svc["logo"], _resource_path("assets", "logos", svc["logo"]), subsample=6)
            if logo_img is not None:
                logo_lbl = tk.Label(logo_box, image=logo_img, background=p["canvas"])
                logo_lbl.pack(expand=True)
            else:
                logo_lbl = tk.Label(logo_box, text="●", foreground=p["accent"], background=p["canvas"])
                logo_lbl.pack(expand=True)

            text_box = tk.Frame(body, background=p["raised"])
            text_box.pack(side="left", fill="x", expand=True)
            t_lbl = tk.Label(text_box, text=svc["title"], foreground=p["text"], background=p["raised"], font=("TkDefaultFont", 10, "bold"), anchor="w")
            t_lbl.pack(anchor="w")
            s_lbl = tk.Label(text_box, text=svc["subtitle"], foreground=p["muted"], background=p["raised"], font=("TkDefaultFont", 9), anchor="w")
            s_lbl.pack(anchor="w")

            check_lbl = tk.Label(body, text="✓", foreground=p["accent"], background=p["raised"], font=("TkDefaultFont", 11, "bold"))
            check_lbl.pack(side="right", padx=(4, 0))

            self.service_cards[svc["id"]] = {
                "border": border,
                "body": body,
                "text_box": text_box,
                "title": t_lbl,
                "sub": s_lbl,
                "check": check_lbl,
            }
            _bind_click_recursive(border, lambda sid=svc["id"]: self._select_service(sid))

        # --- SHARE LINK ROW ---
        self._field_header(card, "SHARE LINK", "Paste the public link").pack(fill="x", pady=(0, 8))
        self.url_frame = tk.Frame(card, background=p["line"], padx=1, pady=1)
        self.url_frame.pack(fill="x", pady=(0, 18))
        url_inner = tk.Frame(self.url_frame, background=p["raised"], padx=12, pady=10)
        url_inner.pack(fill="x")

        self.url_entry = tk.Entry(
            url_inner,
            textvariable=self.url_var,
            background=p["raised"],
            foreground=p["text"],
            insertbackground=p["text"],
            selectbackground=p["accent"],
            selectforeground="#ffffff",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("TkDefaultFont", 11),
        )
        self.url_entry.pack(fill="x", ipady=3)
        self._refresh_link_placeholder()
        self.url_entry.bind("<FocusIn>", self._on_url_focus_in)
        self.url_entry.bind("<FocusOut>", self._on_url_focus_out)
        self.url_var.trace_add("write", self._on_url_changed)
        self._attach_context_menu(self.url_entry, is_url=True)

        # --- SAVE OUTPUT AS ROW ---
        self._field_header(card, "SAVE OUTPUT AS", "Output folder · .txt").pack(fill="x", pady=(0, 8))
        self.output_frame = tk.Frame(card, background=p["line"], padx=1, pady=1)
        self.output_frame.pack(fill="x", pady=(0, 20))
        out_inner = tk.Frame(self.output_frame, background=p["raised"], padx=10, pady=7)
        out_inner.pack(fill="x")

        tk.Label(out_inner, text="📁", foreground=p["muted"], background=p["raised"], font=("TkDefaultFont", 11)).pack(side="left", padx=(2, 8))

        self.output_entry = tk.Entry(
            out_inner,
            textvariable=self.output_var,
            background=p["raised"],
            foreground=p["text"],
            insertbackground=p["text"],
            selectbackground=p["accent"],
            selectforeground="#ffffff",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("TkFixedFont", 10),
        )
        self.output_entry.pack(side="left", fill="x", expand=True)
        self.output_entry.bind("<FocusIn>", lambda _e: self.output_frame.configure(background=p["accent"]))
        self.output_entry.bind("<FocusOut>", lambda _e: self.output_frame.configure(background=p["line"]))
        self._attach_context_menu(self.output_entry, is_url=False)

        self.browse_btn_frame = tk.Frame(
            out_inner,
            background="#2c284a",
            padx=12,
            pady=5,
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.browse_btn_frame.pack(side="right", padx=(8, 0))
        self.browse_btn_lbl = tk.Label(
            self.browse_btn_frame,
            text="Browse…",
            foreground="#cfc7ff",
            background="#2c284a",
            font=("TkDefaultFont", 10, "bold"),
        )
        self.browse_btn_lbl.pack()
        _bind_click_recursive(self.browse_btn_frame, self._browse_output)

        # --- ACTION ROW ---
        action_row = tk.Frame(card, background=p["surface"])
        action_row.pack(fill="x")

        self.export_btn_frame = tk.Frame(
            action_row,
            background=p["accent"],
            padx=18,
            pady=10,
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.export_btn_frame.pack(side="left")
        self.export_btn_lbl = tk.Label(
            self.export_btn_frame,
            text="⬇  Export chat",
            foreground="#ffffff",
            background=p["accent"],
            font=("TkDefaultFont", 11, "bold"),
        )
        self.export_btn_lbl.pack()
        _bind_click_recursive(self.export_btn_frame, self._start_export)

        tk.Label(
            action_row,
            text="Ready for ChatGPT, Codex, Claude, and Gemini.",
            foreground=p["muted"],
            background=p["surface"],
            font=("TkDefaultFont", 10),
        ).pack(side="left", padx=(14, 0))

        # --- Progress container inside card ---
        self.progress_frame = tk.Frame(card, background=p["raised"], padx=12, pady=10)
        self.progress_title = tk.Label(self.progress_frame, text="", foreground=p["text"], background=p["raised"], font=("TkDefaultFont", 10, "bold"), anchor="w")
        self.progress_title.pack(fill="x")
        self.progress_bar = ttk.Progressbar(self.progress_frame, mode="determinate", maximum=100, style="Custom.Horizontal.TProgressbar")
        self.progress_bar.pack(fill="x", pady=(6, 4))
        self.progress_details = tk.Label(self.progress_frame, text="", foreground=p["muted"], background=p["raised"], font=("TkDefaultFont", 9), anchor="w")
        self.progress_details.pack(fill="x")

        # --- Status footer ---
        status_row = tk.Frame(inner, background=p["canvas"])
        status_row.pack(fill="x", pady=(18, 0))
        self.status_icon = tk.Label(status_row, text="ⓘ", foreground=p["cyan"], background=p["canvas"], font=("TkDefaultFont", 11, "bold"))
        self.status_icon.pack(side="left", anchor="n", padx=(0, 8))
        self.status_label = tk.Label(
            status_row,
            textvariable=self.status_var,
            foreground=p["muted"],
            background=p["canvas"],
            font=("TkDefaultFont", 10),
            wraplength=590,
            justify="left",
            anchor="w",
        )
        self.status_label.pack(side="left", fill="x", expand=True)

        self._select_service("ChatGPT / Codex")

    def _build_donate_view(self, parent: tk.Frame) -> None:
        p = PALETTE
        inner = tk.Frame(parent, background=p["canvas"])
        inner.pack(fill="both", expand=True, padx=32, pady=30)

        hdr = tk.Frame(inner, background=p["canvas"])
        hdr.pack(anchor="w")
        tk.Label(hdr, text="☕  Buy me a coffee", foreground=p["text"], background=p["canvas"], font=("TkDefaultFont", 22, "bold")).pack(side="left")

        tk.Label(
            inner,
            text="If AI Chat Exporter helps you, you can support its development via crypto.",
            foreground=p["muted"],
            background=p["canvas"],
            font=("TkDefaultFont", 11),
        ).pack(anchor="w", pady=(4, 22))

        card_border = tk.Frame(inner, background=p["line"], padx=1, pady=1)
        card_border.pack(fill="x")
        card = tk.Frame(card_border, background=p["surface"], padx=20, pady=20)
        card.pack(fill="x")

        self._field_header(card, "NETWORK", "Select a network to view QR code").pack(fill="x", pady=(0, 8))

        net_row = tk.Frame(card, background=p["surface"])
        net_row.pack(fill="x", pady=(0, 18))

        self.net_cards: dict[str, dict] = {}
        for idx, net in enumerate(DONATION_NETWORKS):
            net_row.columnconfigure(idx, weight=1, uniform="net")
            border = tk.Frame(
                net_row,
                background=p["line"],
                padx=1,
                pady=1,
                cursor="pointinghand" if sys.platform == "darwin" else "hand2",
            )
            border.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))
            body = tk.Frame(border, background=p["raised"], padx=10, pady=10)
            body.pack(fill="both", expand=True)

            center = tk.Frame(body, background=p["raised"])
            center.pack(expand=True)
            dot = tk.Label(center, text="●", foreground=net["color"], background=p["raised"], font=("TkDefaultFont", 9))
            dot.pack(side="left", padx=(0, 6))
            lbl = tk.Label(center, text=net["name"], foreground=p["muted"], background=p["raised"], font=("TkDefaultFont", 10, "bold"))
            lbl.pack(side="left")

            self.net_cards[net["name"]] = {"border": border, "body": body, "center": center, "dot": dot, "lbl": lbl, "meta": net}
            _bind_click_recursive(border, lambda n=net["name"]: self._select_network(n))

        # QR Box
        qr_wrap = tk.Frame(card, background="#ffffff", padx=12, pady=12)
        qr_wrap.pack(pady=(4, 14))
        self.qr_img_label = tk.Label(qr_wrap, background="#ffffff")
        self.qr_img_label.pack()

        self.wallet_title_lbl = tk.Label(card, text="", foreground=p["muted"], background=p["surface"], font=("TkDefaultFont", 10, "bold"))
        self.wallet_title_lbl.pack(pady=(0, 6))

        # Wallet address + Copy button
        addr_border = tk.Frame(card, background=p["line"], padx=1, pady=1)
        addr_border.pack(fill="x")
        addr_box = tk.Frame(addr_border, background=p["raised"], padx=12, pady=8)
        addr_box.pack(fill="x")

        self.donate_addr_entry = tk.Entry(
            addr_box,
            textvariable=self.donate_addr_var,
            background=p["raised"],
            foreground=p["text"],
            readonlybackground=p["raised"],
            selectbackground=p["accent"],
            selectforeground="#ffffff",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("TkFixedFont", 10),
            state="readonly",
        )
        self.donate_addr_entry.pack(side="left", fill="x", expand=True)

        self.copy_btn_frame = tk.Frame(
            addr_box,
            background=p["accent"],
            padx=14,
            pady=6,
            cursor="pointinghand" if sys.platform == "darwin" else "hand2",
        )
        self.copy_btn_frame.pack(side="right", padx=(10, 0))
        self.copy_btn_lbl = tk.Label(
            self.copy_btn_frame,
            text="Copy",
            foreground="#ffffff",
            background=p["accent"],
            font=("TkDefaultFont", 10, "bold"),
        )
        self.copy_btn_lbl.pack()
        _bind_click_recursive(self.copy_btn_frame, self._copy_wallet_address)

        note_row = tk.Frame(inner, background=p["canvas"])
        note_row.pack(fill="x", pady=(16, 0))
        self.donate_shield = tk.Label(note_row, text="🛡", foreground=p["cyan"], background=p["canvas"], font=("TkDefaultFont", 11))
        self.donate_shield.pack(side="left", padx=(0, 8))
        tk.Label(note_row, textvariable=self.donate_note_var, foreground=p["muted"], background=p["canvas"], font=("TkDefaultFont", 10)).pack(side="left")

    def _field_header(self, parent: tk.Widget, left_text: str, right_text: str) -> tk.Frame:
        p = PALETTE
        row = tk.Frame(parent, background=p["surface"])
        tk.Label(row, text=left_text, foreground=p["muted"], background=p["surface"], font=("TkDefaultFont", 9, "bold")).pack(side="left")
        tk.Label(row, text=right_text, foreground=p["muted_dim"], background=p["surface"], font=("TkDefaultFont", 9)).pack(side="right")
        return row

    def _select_service(self, service_id: str) -> None:
        if self.is_busy:
            return
        p = PALETTE
        self.service_var.set(service_id)
        for sid, refs in self.service_cards.items():
            sel = sid == service_id
            bg = p["accent_soft"] if sel else p["raised"]
            refs["border"].configure(background=p["accent"] if sel else p["line"])
            refs["body"].configure(background=bg)
            refs["text_box"].configure(background=bg)
            refs["title"].configure(background=bg)
            refs["sub"].configure(background=bg)
            refs["check"].configure(background=bg, text="✓" if sel else "")
        self._refresh_link_placeholder()

    def _select_network(self, network_name: str) -> None:
        self.selected_network = network_name
        p = PALETTE
        selected_meta = DONATION_NETWORKS[0]
        for net in DONATION_NETWORKS:
            if net["name"] == network_name:
                selected_meta = net
                break

        for name, refs in self.net_cards.items():
            sel = name == network_name
            meta = refs["meta"]
            bg = meta["soft"] if sel else p["raised"]
            refs["border"].configure(background=meta["color"] if sel else p["line"])
            refs["body"].configure(background=bg)
            refs["center"].configure(background=bg)
            refs["dot"].configure(background=bg)
            refs["lbl"].configure(background=bg, foreground=p["text"] if sel else p["muted"])

        qr_img = self._load_png(selected_meta["qr"], _resource_path("assets", "qr", selected_meta["qr"]), subsample=2)
        if qr_img is not None:
            self.qr_img_label.configure(image=qr_img, text="")
        else:
            self.qr_img_label.configure(image="", text=f"QR missing: {selected_meta['qr']}", foreground="#111111")

        self.wallet_title_lbl.configure(text=f"{selected_meta['name']} Wallet Address")
        self.donate_addr_var.set(selected_meta["address"])
        self.donate_note_var.set(f"Please send only via the {selected_meta['name']} network.")
        self.donate_shield.configure(foreground=selected_meta["color"])
        self.copy_btn_frame.configure(background=p["accent"])
        self.copy_btn_lbl.configure(background=p["accent"], text="Copy")

    def _copy_wallet_address(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.donate_addr_var.get())
        self.copy_btn_frame.configure(background=PALETTE["green"])
        self.copy_btn_lbl.configure(background=PALETTE["green"], text="✓ Copied!")
        self.root.after(
            1800,
            lambda: (
                self.copy_btn_frame.winfo_exists()
                and self.copy_btn_frame.configure(background=PALETTE["accent"]),
                self.copy_btn_lbl.winfo_exists()
                and self.copy_btn_lbl.configure(background=PALETTE["accent"], text="Copy"),
            ),
        )

    def _attach_context_menu(self, widget: tk.Entry, is_url: bool = False) -> None:
        p = PALETTE
        menu = tk.Menu(
            self.root,
            tearoff=0,
            background=p["menu_bg"],
            foreground=p["menu_fg"],
            activebackground=p["accent"],
            activeforeground="#ffffff",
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
                self.url_entry.configure(foreground=PALETTE["text"])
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
        self.url_frame.configure(background=PALETTE["accent"])
        if self.url_var.get() == self.url_placeholder:
            self.url_var.set("")
            self.url_entry.configure(foreground=PALETTE["text"])

    def _on_url_focus_out(self, _event=None) -> None:
        self.url_frame.configure(background=PALETTE["line"])
        if not self.url_var.get().strip():
            self.url_var.set(self.url_placeholder)
            self.url_entry.configure(foreground=PALETTE["muted_dim"])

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
                self._select_service(mapping[detected])

    def _refresh_link_placeholder(self) -> None:
        placeholders = {s["id"]: s["placeholder"] for s in SERVICES}
        self.url_placeholder = placeholders.get(self.service_var.get(), "https://chatgpt.com/share/…")
        current = self.url_var.get()
        if not current or current in placeholders.values():
            self.url_var.set(self.url_placeholder)
            self.url_entry.configure(foreground=PALETTE["muted_dim"])

    def _browse_output(self) -> None:
        if self.is_busy:
            return
        current = Path(self.output_var.get()).expanduser()
        start_dir = current if current.is_dir() else (current.parent if current.parent.exists() else Path.home())
        selected = filedialog.askdirectory(
            parent=self.root,
            title="Choose where to save transcripts",
            initialdir=str(start_dir),
        )
        if selected:
            self.output_var.set(selected)

    def _start_export(self) -> None:
        if self.is_busy:
            return
        url = self.url_var.get().strip()
        if url == self.url_placeholder:
            url = ""
        output = self.output_var.get().strip()
        if not url:
            self._set_status("Add a share link before exporting.", error=True)
            messagebox.showwarning("Share link required", "Paste a ChatGPT, Codex, Claude, or Gemini share link.", parent=self.root)
            self.url_entry.focus_set()
            return
        if not output:
            self._set_status("Choose where to save the transcript.", error=True)
            messagebox.showwarning("Save location required", "Choose the output file path.", parent=self.root)
            return

        detected = detect_service(url)
        if detected == "unknown":
            self._set_status("Unsupported link. Use a ChatGPT, Codex, Claude, or Gemini share link.", error=True)
            messagebox.showerror("Unsupported link", "This does not look like a supported ChatGPT, Codex, Claude, or Gemini share link.", parent=self.root)
            return

        mapping = {"chatgpt": "ChatGPT / Codex", "codex": "ChatGPT / Codex", "claude": "Claude", "gemini": "Gemini"}
        if detected in mapping:
            self._select_service(mapping[detected])

        dest_path = Path(output).expanduser()
        if (
            dest_path.suffix.lower() == ".txt"
            and dest_path.name.lower() != "conversation.txt"
            and dest_path.is_file()
            and not messagebox.askyesno(
                "Replace existing file?",
                f"This file already exists:\n{dest_path}\n\nReplace it?",
                parent=self.root,
            )
        ):
            return

        self._set_busy(True, "Connecting to the shared conversation…")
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
            title = ""
            if isinstance(conversation, dict):
                title = str(conversation.get("title") or conversation.get("snapshot_name") or "").strip()
            auto_name = safe_filename(title, f"{service}-conversation") + ".txt"
            if destination.is_dir() or destination.suffix.lower() != ".txt":
                destination = destination / auto_name
            elif destination.name.lower() == "conversation.txt":
                destination = destination.with_name(auto_name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(transcript, encoding="utf-8")
            self.events.put(("success", str(destination), len(messages), hidden_files))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            set_install_progress_callback(None)

    def _set_status(self, message: str, error: bool = False) -> None:
        self.is_error = error
        self.status_var.set(message)
        color = PALETTE["orange"] if error else PALETTE["muted"]
        icon_color = PALETTE["orange"] if error else PALETTE["cyan"]
        self.status_label.configure(foreground=color)
        self.status_icon.configure(foreground=icon_color, text="⚠" if error else "ⓘ")

    def _set_busy(self, busy: bool, status: str) -> None:
        self.is_busy = busy
        state = "disabled" if busy else "normal"
        self.url_entry.configure(state=state)
        self.output_entry.configure(state=state)
        btn_bg = PALETTE["raised"] if busy else PALETTE["accent"]
        self.export_btn_frame.configure(background=btn_bg)
        self.export_btn_lbl.configure(background=btn_bg, text="Exporting…" if busy else "⬇  Export chat")
        self._set_status(status, error=False)
        if not busy:
            self.progress_bar.stop()
            self.progress_frame.pack_forget()

    def _process_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "install_progress":
                    self._update_install_progress(event[1])
                elif event[0] == "success":
                    _, path, count, hidden_files = event
                    message = f"Export complete: {count} messages saved to {path}"
                    if hidden_files:
                        message += "\nNote: Claude hides some pasted files in shared chats."
                    self._set_busy(False, message)
                    self.url_var.set("")
                    self._refresh_link_placeholder()
                    self.url_entry.focus_set()
                else:
                    self._set_busy(False, event[1])
                    self._set_status(event[1], error=True)
                    messagebox.showerror("Export failed", event[1], parent=self.root)
        except queue.Empty:
            pass
        self.root.after(120, self._process_events)

    def _update_install_progress(self, progress: dict) -> None:
        if progress.get("kind") == "complete":
            self.progress_bar.stop()
            self.progress_frame.pack_forget()
            return

        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill="x", pady=(14, 0))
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
