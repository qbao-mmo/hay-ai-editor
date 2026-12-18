#!/bin/zsh
set -eu
cd "${0:A:h}"
export HAY_VOCALS="$PWD"
export PYTHONDONTWRITEBYTECODE=1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
runtime="$PWD/versions/HAY AI Editor.app/Contents/Resources/python-macos-arm64"
if [[ -x "$runtime/bin/python3.12" ]]; then
    export PYTHONHOME="$runtime"
    export PYTHONPATH="$PWD/editor:$HOME/Library/Application Support/HAY AI Editor/v3.30/ai-site-packages"
    exec "$runtime/bin/python3.12" "$PWD/editor/app.py"
fi
if [[ ! -x .venv/bin/python ]]; then
    echo "Cần cài môi trường Python theo hướng dẫn trong README.md."
    exit 1
fi
export PYTHONPATH="$PWD/editor"
exec .venv/bin/python "$PWD/editor/app.py"
