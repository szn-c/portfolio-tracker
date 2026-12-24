@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Potrzebny jest Python 3.11 lub nowszy: https://www.python.org/downloads/
  echo Podczas instalacji zaznacz "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -e . || (pause & exit /b 1)
.venv\Scripts\python -m portfel %*
pause
