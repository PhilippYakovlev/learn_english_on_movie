#!/bin/bash
# Mac и Linux: запускает плеер и открывает его в браузере.
cd "$(dirname "$0")" || exit 1
# Сначала Python из Homebrew или с python.org: системному Python на Mac Google Переводчик часто отвечает отказом.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3 >/dev/null; then
  echo "Нужен Python 3: https://www.python.org/downloads/"
  read -r -p "Нажмите Enter, чтобы закрыть окно. "
  exit 1
fi
exec python3 server.py --open
