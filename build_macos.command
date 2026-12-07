#!/bin/bash
# build_macos.command — Build the macOS .app bundle
# Creates: dist/AI Chat Exporter.app (Native SwiftUI + WebKit + Python export engine)
set -euo pipefail
cd "$(dirname "$0")"

# --- Python selection ---
if [ -n "${PYTHON:-}" ]; then
  PYTHON_BIN="$PYTHON"
elif command -v python3.14 &>/dev/null; then
  PYTHON_BIN="$(command -v python3.14)"
elif command -v python3.13 &>/dev/null; then
  PYTHON_BIN="$(command -v python3.13)"
elif command -v python3.12 &>/dev/null; then
  PYTHON_BIN="$(command -v python3.12)"
elif command -v python3 &>/dev/null; then
  PYTHON_BIN="$(command -v python3)"
else
  PYTHON_BIN="/usr/bin/python3"
fi

BUILD_ENV="${BUILD_ENV:-.build_macos_venv}"
BUILD_PY="$BUILD_ENV/bin/python"
MACOS_ARCH="${MACOS_ARCH:-$(uname -m)}"

if [ "$MACOS_ARCH" != "arm64" ] && [ "$MACOS_ARCH" != "x86_64" ]; then
  echo "MACOS_ARCH must be arm64 or x86_64."
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; assert sys.version_info >= (3, 9)' >/dev/null 2>&1; then
  echo "Python 3.9+ required. Install Python 3 or set PYTHON=..."
  exit 1
fi

# --- Build venv ---
if [ -x "$BUILD_PY" ] && ! "$BUILD_PY" -c 'import sys; assert sys.version_info >= (3, 9)' >/dev/null 2>&1; then
  rm -rf "$BUILD_ENV"
fi
if [ ! -x "$BUILD_PY" ]; then
  "$PYTHON_BIN" -m venv "$BUILD_ENV"
fi
if ! "$BUILD_PY" -c 'import PyInstaller' >/dev/null 2>&1; then
  "$BUILD_PY" -m pip install --quiet pyinstaller
fi

# --- Build Python engine (one-file, DO NOT STRIP to avoid corrupting self-extracting archive) ---
export PYINSTALLER_CONFIG_DIR="${PYINSTALLER_CONFIG_DIR:-$PWD/.pyinstaller_cache}"
"$BUILD_PY" -m PyInstaller \
  --noconfirm --clean --onefile --console \
  --name ExporterCore \
  --exclude-module tkinter \
  --exclude-module unittest \
  --exclude-module pydoc \
  --exclude-module doctest \
  --exclude-module test \
  chatgpt_share_to_txt.py

# --- Build Swift app with WebKit ---
mkdir -p .swift-build .swift-module-cache

SDK_PATH="${MACOS_SDK_PATH:-}"
if [ -z "$SDK_PATH" ]; then
  SDK_PATH="$(xcrun --show-sdk-path 2>/dev/null || true)"
fi
SWIFT_SDK_ARGS=()
if [ -n "$SDK_PATH" ]; then SWIFT_SDK_ARGS=(-sdk "$SDK_PATH"); fi

swiftc -parse-as-library "${SWIFT_SDK_ARGS[@]}" \
  -module-cache-path "$PWD/.swift-module-cache" \
  -target "$MACOS_ARCH-apple-macosx13.0" -swift-version 5 -O -whole-module-optimization \
  -framework SwiftUI -framework AppKit -framework UniformTypeIdentifiers -framework WebKit \
  Sources/ChatGPTShareExporter/ChatGPTShareExporterApp.swift \
  -o .swift-build/ChatGPTShareExporter

# --- Assemble .app bundle ---
APP="dist/AI Chat Exporter.app"
CONTENTS="$APP/Contents"
rm -rf "$APP"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources"
cp ".swift-build/ChatGPTShareExporter" "$CONTENTS/MacOS/ChatGPTShareExporter"
cp "dist/ExporterCore" "$CONTENTS/Resources/ExporterCore"
if [ -f "Sources/ChatGPTShareExporter/AppIcon.icns" ]; then
  cp "Sources/ChatGPTShareExporter/AppIcon.icns" "$CONTENTS/Resources/AppIcon.icns"
fi
if [ -d "Sources/ChatGPTShareExporter/Logos" ]; then
  cp Sources/ChatGPTShareExporter/Logos/*.png "$CONTENTS/Resources/"
fi
if [ -d "assets/qr" ]; then
  cp assets/qr/*.png "$CONTENTS/Resources/"
fi
printf 'APPL????' > "$CONTENTS/PkgInfo"
cat > "$CONTENTS/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key><string>ChatGPTShareExporter</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIdentifier</key><string>com.aliabiyar.ai-chat-exporter</string>
  <key>CFBundleDisplayName</key><string>AI Chat Exporter</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>AI Chat Exporter</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>2.0</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleSupportedPlatforms</key><array><string>MacOSX</string></array>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsArbitraryLoads</key><true/>
  </dict>
</dict>
</plist>
PLIST
chmod +x "$CONTENTS/MacOS/ChatGPTShareExporter" "$CONTENTS/Resources/ExporterCore"

# --- Ad-hoc codesign all binaries ---
codesign -s - --force "$CONTENTS/Resources/ExporterCore"
codesign -s - --force "$CONTENTS/MacOS/ChatGPTShareExporter"
codesign -s - --force "$APP"

codesign -v "$APP"

APP_SIZE=$(du -sh "$APP" | cut -f1)
echo ""
echo "✅ macOS app successfully built: $APP ($MACOS_ARCH, $APP_SIZE)"
echo ""
