# AI Chat Exporter

Export public **ChatGPT**, **Codex**, **Claude**, and **Gemini** share links into clean, readable plain-text (`.txt`) transcripts.

[📖 راهنمای فارسی](#-راهنمای-فارسی) · [⬇️ Download Latest Release](https://github.com/aliiabiyar/Ai-Chat-Exporter/releases/latest)

---

<!-- 🖼️ To add screenshots: drag & drop your images here on GitHub's web editor, or place them in an `assets/` folder -->

## ✨ Features

- **ChatGPT & Codex** — Pure Python, zero external dependencies
- **Gemini** — Direct public share RPC, zero external dependencies
- **Claude** — Native WebKit capture on macOS (or Playwright fallback on Windows/CLI)
- **Auto-detects service** from the pasted share link
- **Native macOS App** (SwiftUI + WebKit + bundled engine)
- **Portable Windows `.exe`** (single file, no Python installation required)
- **Python GUI & CLI** (cross-platform Tkinter interface + interactive terminal mode)

## ⬇️ Download & Install (macOS & Windows)

Go to the [**Releases page**](https://github.com/aliiabiyar/Ai-Chat-Exporter/releases/latest) and download the file for your system:

- **macOS:** `AI.Chat.Exporter.app.zip` (unzip and move `AI Chat Exporter.app` to Applications)
- **Windows:** `AI Chat Exporter.exe` (double-click to run)

### ⚠️ macOS Security Warning ("Apple could not verify...")

Because this app is open-source and not notarized with a paid Apple Developer account, macOS Gatekeeper may block it on first launch:

**Method 1 — System Settings (Recommended):**
1. Click **Done** on the warning popup (do **not** click Move to Trash).
2. Open **System Settings** → **Privacy & Security**.
3. Scroll down to the **Security** section and click **Open Anyway** next to `"AI Chat Exporter"`.
4. Enter your Mac password and click **Open**.

**Method 2 — Terminal:**
```bash
xattr -cr "/Applications/AI Chat Exporter.app"
```
*(If the app is still in your Downloads folder, use `~/Downloads/AI\ Chat\ Exporter.app`.)*

### ⚠️ Windows SmartScreen Warning
If Windows shows *"Windows protected your PC"*, click **More info** → **Run anyway**.

---

## 🐍 Using the Python Version (GUI & Terminal)

You can run the app directly with **Python 3.9+** (no `pip install` needed for ChatGPT, Codex, or Gemini):

1. Click the green **`<> Code`** button at the top of this page → **Download ZIP** and extract it (or `git clone https://github.com/aliiabiyar/Ai-Chat-Exporter.git`).
2. Open a terminal inside the folder:

**Graphical Interface (GUI):**
```bash
# macOS / Linux
python3 app.py

# Windows
python app.py
```
*(macOS users can also double-click `Export Chat.command`.)*

**Terminal / Command Line (CLI):**
```bash
# Interactive menu
python3 chatgpt_share_to_txt.py

# Direct export
python3 chatgpt_share_to_txt.py "https://chatgpt.com/share/..."
python3 chatgpt_share_to_txt.py "https://claude.ai/share/..."
python3 chatgpt_share_to_txt.py "https://share.gemini.google/..."

# Custom output file
python3 chatgpt_share_to_txt.py "URL" -o my_chat.txt
```

## 🔗 Supported URLs

| Service | URL Format |
|---------|------------|
| ChatGPT | `https://chatgpt.com/share/<uuid>` |
| Codex   | `https://chatgpt.com/s/cx_<id>` |
| Claude  | `https://claude.ai/share/<uuid>` |
| Gemini  | `https://share.gemini.google/<id>` or `https://gemini.google.com/share/<id>` |

> **Note on Claude pasted files:** Claude share links hide pasted file contents by design. To export conversations including uploaded files, use Claude → Settings → Export Data.

---

# 🇮🇷 راهنمای فارسی

با **AI Chat Exporter** می‌توانید لینک‌های اشتراک‌گذاری عمومی (**Share Link**) چت‌های **ChatGPT**، **Codex**، **Claude** و **Gemini** را به صورت مستقیم به یک فایل متنی مرتب (`.txt`) تبدیل و ذخیره کنید.

### ✨ امکانات
* پشتیبانی کامل از **ChatGPT**، **Codex**، **Claude** و **Gemini**
* تشخیص خودکار سرویس از روی لینک
* دارای نسخه اختصاصی **مک (SwiftUI)**، نسخه نصبی **ویندوز (`.exe`)** و نسخه **پایتون (گرافیکی و ترمینال)**
* بدون نیاز به نصب هیچ ابزار اضافی برای ChatGPT، Codex و Gemini

---

### ⬇️ دانلود نسخه آماده (مک و ویندوز)

از بخش [**Releases**](https://github.com/aliiabiyar/Ai-Chat-Exporter/releases/latest) فایل متناسب با سیستم خود را دانلود کنید:
* **مک (macOS):** فایل `AI.Chat.Exporter.app.zip` را دانلود کرده، از حالت فشرده خارج کنید و برنامه را به پوشه `Applications` منتقل کنید.
* **ویندوز (Windows):** فایل `AI Chat Exporter.exe` را دانلود و اجرا کنید (نیاز به نصب پایتون ندارد).

---

### ⚠️ حل خطای امنیتی مک هنگام اولین اجرا (`Apple could not verify...`)

به دلیل اینکه برنامه رایگان و متن‌باز است و با اکانت پولی اپل امضا نشده، مک در اجرای اول این پیام را نمایش می‌دهد. برای باز کردن برنامه کافیست یکی از دو روش زیر را انجام دهید:

**روش اول (از طریق تنظیمات مک — بسیار ساده):**
1. روی پنجره خطا دکمه **Done** را بزنید (به هیچ وجه *Move to Trash* را نزنید).
2. وارد **System Settings** (تنظیمات مک) شوید و به بخش **Privacy & Security** بروید.
3. به پایین صفحه (بخش Security) اسکرول کنید؛ کنار پیام مربوط به `AI Chat Exporter` روی دکمه **Open Anyway** کلیک کنید.
4. رمز مک را وارد کرده و **Open** را بزنید (این کار فقط یک‌بار لازم است).

**روش دوم (از طریق ترمینال):**
اگر برنامه را در پوشه Applications گذاشته‌اید، این دستور را در Terminal اجرا کنید:
```bash
xattr -cr "/Applications/AI Chat Exporter.app"
```
*(اگر فایل هنوز در پوشه Downloads است، از `~/Downloads/AI\ Chat\ Exporter.app` استفاده کنید.)*

> **نکته برای کاربران ویندوز:** اگر ویندوز پیام امنیتی *Windows protected your PC* داد، روی **More info** و سپس **Run anyway** کلیک کنید.

---

### 🐍 روش استفاده از نسخه پایتون (گرافیکی و نوشتاری)

اگر می‌خواهید از سورس پایتون استفاده کنید (نیازمند **Python 3.9** به بالا):

1. از بالای همین صفحه روی دکمه سبز **`<> Code`** کلیک کرده و **Download ZIP** را بزنید (و فایل را از حالت فشرده خارج کنید).
2. داخل پوشه برنامه، **Terminal** (در مک) یا **CMD** (در ویندوز) را باز کنید:

**اجرای نسخه گرافیکی (GUI):**
```bash
python3 app.py
```
*(در ویندوز اگر `python3` کار نکرد از `python app.py` استفاده کنید. در مک می‌توانید مستقیم روی `Export Chat.command` دوبار کلیک کنید.)*

**اجرای نسخه نوشتاری (ترمینال):**
```bash
# اجرای منوی تعاملی
python3 chatgpt_share_to_txt.py

# یا ارسال مستقیم لینک
python3 chatgpt_share_to_txt.py "لینک چت شما"
```

---

## License

MIT
