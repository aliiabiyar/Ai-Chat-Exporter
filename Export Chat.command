#!/bin/bash
cd "$(dirname "$0")"
if [ -d "dist/AI Chat Exporter.app" ]; then
  open "dist/AI Chat Exporter.app"
elif [ -d "dist/AI Exporter.app" ]; then
  open "dist/AI Exporter.app"
elif command -v python3.14 >/dev/null 2>&1 && python3.14 -c 'import tkinter' >/dev/null 2>&1; then
  python3.14 app.py
elif command -v python3 >/dev/null 2>&1 && python3 -c 'import tkinter' >/dev/null 2>&1; then
  python3 app.py
else
  python3 chatgpt_share_to_txt.py
fi
