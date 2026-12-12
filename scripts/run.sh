#!/bin/sh
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
PY="$ROOT/.venv/bin/python"
if [ ! -x "$PY" ]; then
    python3 -m venv "$ROOT/.venv"
fi
if ! "$PY" -c 'import sys,numpy,PySide6.QtWidgets,cv2,imageio_ffmpeg,onnxruntime,importlib.util; from PIL import Image; sys.exit(importlib.util.find_spec("sounddevice") is None)' 2>/dev/null; then
    "$PY" -m pip install -r "$ROOT/requirements.txt"
fi
"$PY" "$ROOT/tools/fetch_models.py"
exec "$PY" "$ROOT/scripts/launch.py" "$@"
