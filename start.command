#!/bin/bash
# Mac и Linux: запускает плеер и открывает его в браузере.
cd "$(dirname "$0")" || exit 1
# Сначала Python из Homebrew или с python.org: системному Python на Mac Google Переводчик часто отвечает отказом.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3 >/dev/null; then
  echo "Python 3 is required: https://www.python.org/downloads/"
  read -r -p "Press Enter to close this window. "
  exit 1
fi
exec python3 server.py --open
