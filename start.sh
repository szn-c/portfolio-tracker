#!/bin/sh
# macOS i Linux: ./start.sh  albo  ./start.sh --demo
set -e
cd "$(dirname "$0")"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "Potrzebny jest Python 3.11 lub nowszy: https://www.python.org/downloads/"
  exit 1
fi
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -e .
exec .venv/bin/python -m portfel "$@"
