#!/bin/sh
# macOS i Linux: ./start.sh  albo  ./start.sh --demo
set -e
cd "$(dirname "$0")"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "Potrzebny jest Python 3.11 lub nowszy: https://www.python.org/downloads/"
  exit 1
fi
if ! cmp -s requirements.txt .venv/zainstalowane.txt; then
  echo "Instaluję biblioteki. Tylko za pierwszym razem, zwykle 1–3 minuty."
  [ -x .venv/bin/python ] || python3 -m venv .venv
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
  cp requirements.txt .venv/zainstalowane.txt
fi
exec .venv/bin/python -m portfel "$@"
