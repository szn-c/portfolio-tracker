@echo off
setlocal
title Portfel
cd /d "%~dp0"
echo.
echo   PORTFEL
echo.
if not exist requirements.txt goto zip

echo   [1/3] Szukam Pythona...
where py >nul 2>nul
if errorlevel 1 goto bezpy
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 goto bezpy
set "PY=py -3"
goto mampythona

:bezpy
python -c "import sys; sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 goto python
set "PY=python"

:mampythona
if not exist .venv\Scripts\python.exe goto instaluj
if not exist .venv\zainstalowane.txt goto instaluj
.venv\Scripts\python.exe -c "import sys; from pathlib import Path as P; sys.exit(P('requirements.txt').read_bytes() != P('.venv/zainstalowane.txt').read_bytes())"
if not errorlevel 1 goto start

:instaluj
echo   [2/3] Instaluje biblioteki. Tylko za pierwszym razem, zwykle 1-3 minuty.
echo         Nie zamykaj tego okna.
echo.
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
if not exist .venv\Scripts\python.exe goto instalacja
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto instalacja
copy /y requirements.txt .venv\zainstalowane.txt >nul
echo.

:start
echo   [3/3] Uruchamiam. Strona otworzy sie sama w przegladarce.
if not "%~1"=="--w-tle" echo         To okno musi zostac otwarte. Zamkniecie okna wylacza program.
echo.
.venv\Scripts\python.exe -m portfel %*
goto koniec

:zip
echo   Nie widze plikow programu. Najpierw rozpakuj caly plik ZIP:
echo   prawy przycisk myszy, "Wyodrebnij wszystkie", i uruchom start.bat z nowego folderu.
goto koniec

:python
echo.
echo   Potrzebny jest Python 3.11 lub nowszy: https://www.python.org/downloads/
echo   Podczas instalacji zaznacz "Add python.exe to PATH", a potem uruchom start.bat ponownie.
goto koniec

:instalacja
echo.
echo   Instalacja sie nie udala. Sprawdz polaczenie z internetem i sprobuj ponownie.
echo   Jesli to nie pomoze, zrob zdjecie tego okna: powod jest kilka linii wyzej.

:koniec
echo.
pause
