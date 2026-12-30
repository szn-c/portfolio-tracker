"""Start bez okna, używany przez autostart Windows. Zwykle uruchamia go start-w-tle.bat."""

import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
sys.path.insert(0, str(root))

from portfel.__main__ import main  # noqa: E402

main(["--tlo", *sys.argv[1:]])
