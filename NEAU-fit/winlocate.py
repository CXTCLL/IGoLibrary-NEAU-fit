#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
winlocate —— 少用子进程、多用 Win32 的小工具
============================================
1. 枚举/结束进程（CreateToolhelp32Snapshot + TerminateProcess）
   —— 不用 tasklist/taskkill，受限终端里也不会因为管道被禁而静默失败
2. 自动定位抢座软件目录：抢座软件正在运行时，直接从进程映像路径反推

被 push_session.py / check_install.py / patch_qrcode.py 共用。
"""

import ctypes
import os
import sys
import time
from ctypes import wintypes

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

APP_EXE_NAME = "IGoLibrary.Ex.Desktop.exe"
DEFAULT_APP_DIR = r"E:\Applicatiom\IGoLibrary-Ex\app"


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_char * 260),
    ]


def processes():
    """返回 [(pid, exe_name), ...]"""
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1 or snap is None:
        return []
    out = []
    try:
        entry = PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
        ok = k32.Process32First(snap, ctypes.byref(entry))
        while ok:
            out.append((int(entry.th32ProcessID),
                        entry.szExeFile.decode("mbcs", "replace")))
            ok = k32.Process32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def pids_by_name(name: str):
    low = name.lower()
    return [pid for pid, exe in processes() if exe.lower() == low]


def tasklist_has(name: str) -> bool:
    return bool(pids_by_name(name))


def kill_by_name(name: str) -> int:
    k32 = ctypes.windll.kernel32
    killed = 0
    for pid in pids_by_name(name):
        h = k32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if h:
            if k32.TerminateProcess(h, 1):
                killed += 1
            k32.CloseHandle(h)
    return killed


def image_path(pid: int):
    """取进程可执行文件完整路径"""
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(2048)
        size = ctypes.c_ulong(2048)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value or None
        return None
    finally:
        k32.CloseHandle(h)


def running_app_dir():
    """抢座软件正在运行时，返回它的 app 目录"""
    for pid in pids_by_name(APP_EXE_NAME):
        p = image_path(pid)
        if p and os.path.exists(p):
            return os.path.dirname(p)
    return None


def resolve_app_dir(default: str = DEFAULT_APP_DIR) -> str:
    """按优先级找出可用的 app 目录：
       1) 环境变量 IGOLIBRARY_APP_DIR
       2) 正在运行的抢座软件的目录
       3) 命令行/调用方给的默认路径
    """
    cands = []
    env = os.environ.get("IGOLIBRARY_APP_DIR")
    if env:
        cands.append(env)
    run = running_app_dir()
    if run:
        cands.append(run)
    cands.append(default)
    for c in cands:
        try:
            if c and os.path.exists(os.path.join(c, APP_EXE_NAME)):
                return c
        except OSError:
            continue
    return default


def describe_app_dir(app_dir: str) -> str:
    exe = os.path.join(app_dir, APP_EXE_NAME)
    if os.path.exists(exe):
        src = "（来自正在运行的软件）" if running_app_dir() == app_dir else ""
        return f"{app_dir} {src}".strip()
    return f"{app_dir}  ← 这里没有 {APP_EXE_NAME}，可能没装或路径不对"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("正在运行的抢座软件目录：", running_app_dir() or "（没在运行）")
    print("最终解析结果：", resolve_app_dir())
