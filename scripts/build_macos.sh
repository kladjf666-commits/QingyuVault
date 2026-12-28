#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
arch=$(uname -m)
mkdir -p build/qingyu.iconset
# Convert the project's own icon with macOS native tools.
for edge in 16 32 128 256 512; do
  sips -s format png -z "$edge" "$edge" qingyu.ico --out "build/qingyu.iconset/icon_${edge}x${edge}.png" >/dev/null
  sips -s format png -z "$((edge*2))" "$((edge*2))" qingyu.ico --out "build/qingyu.iconset/icon_${edge}x${edge}@2x.png" >/dev/null
done
iconutil -c icns build/qingyu.iconset -o build/qingyu.icns
go -C pqhelper build -mod=readonly -trimpath -buildvcs=false -o ../build/qingyu-age .
python -m PyInstaller --onedir --windowed --noconfirm --name QingyuVault \
  --add-binary 'build/qingyu-age:.' --add-data 'docs/age-LICENSES.txt:.' \
  --osx-bundle-identifier com.github.kladjf666commits.qingyuvault \
  --icon build/qingyu.icns --add-data 'brands.json:.' --add-data 'dial-flat.png:.' \
  --collect-data pykeepass --copy-metadata pykeepass --exclude-module tkinter \
  --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick app.py
codesign --force --deep --sign - dist/QingyuVault.app
codesign --verify --deep --strict dist/QingyuVault.app
QT_QPA_PLATFORM=offscreen dist/QingyuVault.app/Contents/MacOS/QingyuVault --self-test
ditto -c -k --keepParent dist/QingyuVault.app "dist/QingyuVault-macOS-$arch.zip"
