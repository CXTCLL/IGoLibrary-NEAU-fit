#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NEAU-fit 单文件命令行工具
=========================
把三个脚本收进一个 exe，双击/命令行都能用。

    NEAU-fit.exe                 刷新会话（等同 refresh）
    NEAU-fit.exe refresh [参数]  读微信 Cookie → 写会话 → 重启软件 → 验证
    NEAU-fit.exe check           体检（补丁 / 清单 / 会话 / 微信库 / 依赖）
    NEAU-fit.exe patch           给 IGoLibrary-Ex 打二维码补丁
    NEAU-fit.exe revert          还原官方原版 DLL
    NEAU-fit.exe --help          看总帮助

子命令后面的参数会原样转给对应脚本，例如：
    NEAU-fit.exe refresh --wait 240
    NEAU-fit.exe patch --app-dir "D:\\Tools\\IGoLibrary-Ex\\app"
"""

import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
for extra in (HERE, os.path.join(HERE, "scripts"), os.path.join(HERE, "tools")):
    if extra not in sys.path:
        sys.path.insert(0, extra)

USAGE = """NEAU-fit — 东北农业大学图书馆抢座软件（IGoLibrary-Ex）配套工具

用法:
  NEAU-fit.exe                  刷新会话（默认；不带参数时就是这么干）
  NEAU-fit.exe refresh [参数]   刷新会话
  NEAU-fit.exe check            体检
  NEAU-fit.exe patch            打二维码补丁
  NEAU-fit.exe revert           还原官方原版 DLL

常用参数（refresh）:
  --wait 240       JWT 过期时最多等 240 秒，你在微信里重新授权后自动接管
  --no-restart     只刷 Cookie，不重启抢座软件
  --no-validate    跳过联网验证
  --force-refresh  不等 JWT 变化，直接推

常用参数（patch / check）:
  --app-dir DIR    指定软件的 app 目录（默认 E:\\Applicatiom\\IGoLibrary-Ex\\app）

例:
  NEAU-fit.exe refresh --wait 240
  NEAU-fit.exe patch --app-dir "D:\\Tools\\IGoLibrary-Ex\\app"
"""


def _run(module_name: str, argv: list) -> int:
    sys.argv = [module_name] + argv
    mod = __import__(module_name)
    fn = getattr(mod, "main")
    result = fn()
    return int(result) if isinstance(result, int) else 0


def main() -> int:
    args = sys.argv[1:]
    if not args:
        return _run("push_session", ["--wait", "240"])
    head = args[0].lower()
    if head in ("-h", "--help", "help", "/?"):
        print(USAGE)
        return 0
    if head in ("refresh", "session", "cookie", "run"):
        return _run("push_session", args[1:])
    if head in ("check", "doctor", "status"):
        return _run("check_install", args[1:])
    if head in ("patch", "fix-qr", "qrcode"):
        return _run("patch_qrcode", args[1:])
    if head in ("revert", "restore", "unpatch"):
        return _run("patch_qrcode", ["--revert"] + args[1:])
    # 未知子命令：当成 refresh 的参数（兼容直接传 --wait 之类的习惯）
    if head.startswith("-"):
        return _run("push_session", args)
    print(f"未知子命令: {args[0]}\n")
    print(USAGE)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        sys.exit(130)
