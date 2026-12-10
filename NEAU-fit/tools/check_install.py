#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
体检：抢座软件 + 二维码补丁 + 会话 当前处于什么状态
===================================================
用法：
    python check_install.py
    python check_install.py --app-dir "D:\\xxx\\app"

全部只读，不改任何东西。
"""

import argparse
import base64
import ctypes
import datetime
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from ctypes import wintypes

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DEFAULT_APP = r"E:\Applicatiom\IGoLibrary-Ex\app"

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
try:
    from winlocate import resolve_app_dir
except ImportError:                      # 退化为固定默认路径
    def resolve_app_dir(d):
        return d
DLL_NAME = "IGoLibrary.Ex.Desktop.dll"
MANIFEST = "update-manifest.json"
BAK_SUFFIX = ".bak-1.0.3"
WX_PROFILES = os.path.join(os.environ.get("APPDATA", ""), "Tencent", "xwechat", "radium", "web", "profiles")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_pngs(data):
    sig, out, i = b"\x89PNG\r\n\x1a\n", [], 0
    while True:
        i = data.find(sig, i)
        if i < 0:
            return out
        if i >= 4:
            ln = int.from_bytes(data[i - 4:i], "little")
            end = i + ln
            if 1000 < ln <= len(data) - i and data[end - 8:end - 4] == b"IEND":
                out.append((i - 4, i, ln))
        i += 1


class CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def read_session():
    ptr = ctypes.c_void_p()
    if not ctypes.windll.advapi32.CredReadW("IGoLibrary-Ex.Session", 1, 0, ctypes.byref(ptr)):
        return None
    try:
        cred = ctypes.cast(ptr, ctypes.POINTER(CREDENTIAL)).contents
        if not cred.CredentialBlob:
            return None
        raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        return raw.decode("utf-16-le", "replace")
    finally:
        ctypes.windll.advapi32.CredFree(ptr)


def jwt_exp(cookie):
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("Authorization="):
            tok = part.split("=", 1)[1]
            try:
                p = tok.split(".")[1]
                p += "=" * (-len(p) % 4)
                data = json.loads(base64.urlsafe_b64decode(p))
                e = data.get("expireAt") or data.get("exp")
                return datetime.datetime.fromtimestamp(e) if e else None
            except Exception:
                return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-dir", default=None, help="软件 app 目录（默认自动查找）")
    a = ap.parse_args()
    a.app_dir = a.app_dir or resolve_app_dir(DEFAULT_APP)
    ok = True

    print("=" * 62)
    print(" IGoLibrary-Ex / NEAU 体检")
    print("=" * 62)

    # 1 软件
    dll = os.path.join(a.app_dir, DLL_NAME)
    exe = os.path.join(a.app_dir, "IGoLibrary.Ex.Desktop.exe")
    print(f"\n[1] 软件目录：{a.app_dir}")
    print(f"    主程序：{'有' if os.path.exists(exe) else '缺失 -> 路径不对'}")
    if not os.path.exists(dll):
        print("    DLL：缺失，放弃后续检查")
        return 1
    print(f"    DLL：{os.path.getsize(dll)} 字节  sha256 {sha256(dll)[:16]}…")
    bak = dll + BAK_SUFFIX
    print(f"    原版备份：{'有（' + os.path.basename(bak) + '）' if os.path.exists(bak) else '没有（可能被更新覆盖过）'}")

    # 2 二维码补丁
    print("\n[2] 二维码补丁状态")
    data = open(dll, "rb").read()
    cands = find_pngs(data)
    if not cands:
        print("    找不到内嵌 PNG，版本结构可能变了")
        ok = False
    else:
        _pre, start, ln = max(cands, key=lambda c: c[2])
        print(f"    内嵌 PNG：{ln} 字节 @ 偏移 {start}")
        if ln < 5000:
            print("    -> 已经是修好的二维码（说明卡）")
        else:
            print("    -> 还是原始那张假二维码（装饰图），扫码不可能成功")
            print("       跑一次  tools\\patch_qrcode.py  修掉它")
            ok = False

    # 3 清单一致性
    mp = os.path.join(a.app_dir, MANIFEST)
    if os.path.exists(mp):
        try:
            doc = json.load(open(mp, encoding="utf-8"))
            item = next((x for x in doc.get("files", []) if x.get("path") == DLL_NAME), None)
            if item:
                match = item.get("sha256", "").lower() == sha256(dll)
                print(f"\n[3] update-manifest.json：{'一致' if match else '不一致（启动器可能提示包损坏）'}")
                if not match:
                    print("       补丁脚本会自动同步；或删掉 manifest 里这一项")
        except Exception as e:
            print(f"\n[3] 读清单失败：{e}")

    # 4 会话
    print("\n[4] 抢座软件里的会话")
    payload = read_session()
    if not payload:
        print("    凭据管理器里没有 IGoLibrary-Ex.Session -> 软件会显示未登录")
        ok = False
    else:
        try:
            obj = json.loads(payload)
            cookie = obj.get("cookie", "")
            exp = jwt_exp(cookie)
            print(f"    Cookie {len(cookie)} 字符，字段：{', '.join(p.split('=')[0] for p in cookie.split('; '))}")
            if exp:
                left = (exp - datetime.datetime.now()).total_seconds() / 60
                state = "有效" if left > 0 else "已过期"
                print(f"    JWT 到期：{exp:%Y-%m-%d %H:%M:%S}（{state}，剩 {left:.0f} 分钟）")
                if left <= 0:
                    ok = False
            else:
                print("    解不出 JWT 到期时间")
        except Exception as e:
            print(f"    会话内容解析失败：{e}")
            ok = False

    # 5 微信 Cookie 库
    print("\n[5] 微信 Cookie 库")
    if not os.path.isdir(WX_PROFILES):
        print("    找不到微信数据目录（没装微信 4.x？）")
    else:
        found = 0
        locked = 0
        for prof in sorted(os.listdir(WX_PROFILES)):
            db = os.path.join(WX_PROFILES, prof, "Network", "Cookies")
            if not os.path.exists(db):
                continue
            n = None
            for opener in (lambda p: sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True, timeout=2),
                           lambda p: sqlite3.connect(p, timeout=2),
                           lambda p: sqlite3.connect("file:" + p.replace("\\", "/") + "?immutable=1", uri=True, timeout=2)):
                try:
                    con = opener(db)
                    n = con.execute("SELECT COUNT(*) FROM cookies WHERE host_key LIKE '%traceint%'").fetchone()[0]
                    con.close()
                    break
                except Exception:
                    n = None
            if n is None:
                locked += 1
                continue
            if n:
                found += n
                print(f"    {prof}: {n} 条 traceint Cookie")
        if found:
            print(f"    合计 {found} 条（可直接读取）")
        elif locked:
            print("    库被微信占着（有未提交事务），这是正常现象：")
            print("    刷新会话脚本会临时关一下微信读库，读完自动帮你开回来")
        else:
            print("    没有任何 traceint Cookie -> 先在微信里打开一次")
            print("    「东北农业大学图书馆」公众号 → 服务 → 座位预约")
            ok = False

    # 6 python 依赖
    print("\n[6] 依赖")
    try:
        import cryptography
        print(f"    cryptography {cryptography.__version__}  OK")
    except ImportError:
        print("    cryptography 缺失：pip install cryptography")
        ok = False

    print("\n" + "=" * 62)
    print(" 结论：" + ("一切正常，直接抢座" if ok else "有项目需要处理，见上面 [x] 提示"))
    print("=" * 62)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
