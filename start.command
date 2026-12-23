#!/bin/bash
# macOS and Linux: starts the player and opens it in the browser.
cd "$(dirname "$0")" || exit 1
# Prefer Python from Homebrew or python.org: Google Translate often refuses the Python built into macOS.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v python3 >/dev/null; then
  echo "Python 3 is required: https://www.python.org/downloads/"
  read -r -p "Press Enter to close this window. "
  exit 1
fi
exec python3 server.py --open
