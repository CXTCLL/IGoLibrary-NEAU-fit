@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set "ROOT=%~dp0"
set "SCRIPTS=%ROOT%scripts\"
cd /d "%ROOT%"
if not exist "%SCRIPTS%push_session.py" (
  echo [x] scripts\push_session.py not found under "%ROOT%"
  pause
  exit /b 1
)
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo [x] Python 3.10+ not found. Install Python and check "Add python.exe to PATH".
  pause
  exit /b 1
)
%PY% -c "import cryptography" >nul 2>nul
if errorlevel 1 (
  echo [i] installing dependency: cryptography
  %PY% -m pip install -q cryptography
)
%PY% "%SCRIPTS%push_session.py" --wait 240 %*
echo.
pause
