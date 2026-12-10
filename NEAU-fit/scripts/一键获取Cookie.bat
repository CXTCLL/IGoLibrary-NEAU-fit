@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title TraceInt Cookie 一键获取

echo ============================================================
echo   TraceInt 图书馆座位系统 - Cookie 提取工具
echo ============================================================
echo.
echo   运行前请确认：微信已经【完全退出】
echo   （右下角托盘图标 -^> 右键 -^> 退出微信）
echo.
echo   按任意键开始，或直接关闭本窗口取消。
pause >nul

rem ---------- 找 Python ----------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo [X] 没有找到 Python。
  echo     请先装 Python 3.10+ : https://www.python.org/downloads/
  echo     安装时勾选 "Add python.exe to PATH"
  echo.
  pause
  exit /b 1
)
echo [i] 使用解释器: %PY%

rem ---------- 依赖 ----------
%PY% -c "import cryptography" >nul 2>nul
if errorlevel 1 (
  echo [i] 缺少 cryptography，正在安装 ...
  %PY% -m pip install --quiet --disable-pip-version-check cryptography
  if errorlevel 1 (
    echo [X] 安装失败。请手动执行:  %PY% -m pip install cryptography
    pause
    exit /b 1
  )
)

rem ---------- 跑 ----------
echo.
%PY% get_cookie.py --clip %*

echo.
echo ------------------------------------------------------------
echo   Cookie 已写入 cookie.txt，并已尝试复制到剪贴板。
echo   把它粘进抢座软件的「身份 Cookie」输入框即可。
echo ------------------------------------------------------------
pause
