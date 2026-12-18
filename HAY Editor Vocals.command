#!/bin/zsh
set -eu
cd "${0:A:h}"
export HAY_VOCALS="$PWD"
export PYTHONHOME="$PWD/versions/HAY AI Editor.app/Contents/Resources/python-macos-arm64"
export PYTHONPATH="$PWD/editor:$HOME/Library/Application Support/HAY AI Editor/v3.30/ai-site-packages"
export PYTHONDONTWRITEBYTECODE=1
export PATH="/opt/homebrew/bin:$PATH"
exec "$PYTHONHOME/bin/python3.12" "$PWD/editor/app.py"
