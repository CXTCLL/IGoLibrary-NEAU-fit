@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
cd /d "%HERE%"
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo [x] Python 3.10+ not found.
  pause
  exit /b 1
)
%PY% -c "import cryptography" >nul 2>nul
if errorlevel 1 %PY% -m pip install -q cryptography
%PY% push_session.py --wait 240 %*
echo.
pause
