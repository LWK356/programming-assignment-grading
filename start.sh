#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3.12 -m venv .venv
fi
if ! .venv/bin/python -c 'import uvicorn,fastapi,pydantic' 2>/dev/null; then
  if [ -d wheels-linux ] && [ "$(uname -m)" = x86_64 ] && [ "$(uname -s)" = Linux ]; then
    .venv/bin/python -m pip install --no-index --find-links wheels-linux -r backend/requirements.txt
  else
    .venv/bin/python -m pip install -r backend/requirements.txt
  fi
fi
exec .venv/bin/python -B -X utf8 start.py "$@"
