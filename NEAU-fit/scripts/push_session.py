#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
刷新 IGoLibrary-Ex 的登录会话（NEAU / traceint）
===============================================
1. 读微信内置浏览器的 Cookie 库（优先不关微信；库被占时临时关掉，读完自动开回来）
2. DPAPI + AES-256-GCM 解出 traceint 的会话 Cookie
3. 拼成完整请求头（只带 Authorization+wechatSESS_ID 会被判 40001「需要登录」）
4. 写进 Windows 凭据管理器 IGoLibrary-Ex.Session，重启抢座软件后自动恢复登录
5. 打一次 GraphQL 验证，打印可约场馆与 JWT 到期时间

关于"打开页面也不换 Cookie"：
    traceint 的 Authorization 是 JWT，签发后 30 分钟固定不变；
    在公众号里重新打开「服务→座位预约」只会轮换 wechatSESS_ID / SERVERID，
    **不会**重签 JWT。所以要么等旧 JWT 过期后再打开页面（那时才会重新走微信授权），
    要么用 --wait 让本脚本盯着，等你重新授权后自动接管。

用法：
    python push_session.py                 # 读取 → 写会话 → 重启软件 → 验证
    python push_session.py --wait 180      # JWT 快过期/没变化时，最多等 180 秒等你重新授权
    python push_session.py --no-restart    # 只刷 Cookie，不动抢座软件
    python push_session.py --no-validate   # 跳过联网验证
    python push_session.py --force-refresh # 只读库，不管新旧，强制推一次
"""

import os
import sys
import json
import time
import base64
import ctypes
import shutil
import sqlite3
import argparse
import datetime
import subprocess
import urllib.request
import ssl
from ctypes import wintypes

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    print("缺少依赖 cryptography，请先 pip install cryptography")
    raise SystemExit(1)

WX_ROOT = os.path.join(os.environ.get("APPDATA", ""), "Tencent", "xwechat", "radium", "web")
WX_PROFILES = os.path.join(WX_ROOT, "profiles")
WX_LOCAL_STATE = os.path.join(WX_ROOT, "Local State")

APP_DIR = r"E:\Applicatiom\IGoLibrary-Ex\app"
APP_EXE = os.path.join(APP_DIR, "IGoLibrary.Ex.Desktop.exe")
APP_LAUNCHER = r"E:\Applicatiom\IGoLibrary-Ex\IGoLibrary-Ex.exe"
APP_PROC = "IGoLibrary.Ex.Desktop.exe"

API_URL = "https://wechat.v2.traceint.com/index.php/graphql/"
ORIGIN = "https://web.traceint.com"
REFERER = "https://web.traceint.com/"
APP_VERSION = "2.0.11"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/81.0.4044.138 Safari/537.36 "
      "NetType/WIFI MicroMessenger/7.0.20.1781(0x6700143B) "
      "WindowsWechat(0x63090719) XWEB/8391 Flue")

LIST_QUERY = ("query list { userAuth { reserve { libs(libType: -1) "
              "{ lib_id lib_name is_open lib_rt { seats_has } } } } }")

def _writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".probe")
        with open(probe, "w") as f:
            f.write("1")
        os.remove(probe)
        return True
    except Exception:
        return False


def data_dir() -> str:
    """找个能写的地方放 cookie.txt / last_jwt.json。
    源码运行 → 脚本目录；exe → %LOCALAPPDATA%\\NEAU-fit，不可写就退到 exe 目录、再退 TEMP。"""
    if not getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(__file__))
        if _writable(base):
            return base
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "NEAU-fit"),
        os.path.dirname(os.path.abspath(sys.executable)),
        os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"), "NEAU-fit"),
    ]
    for c in candidates:
        if _writable(c):
            return c
    return os.environ.get("TEMP") or "."


STATE_FILE = os.path.join(data_dir(), "last_jwt.json")


# ------------------------------------------------------------------ DPAPI / AES-GCM
class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_unprotect(data: bytes) -> bytes:
    buf = ctypes.create_string_buffer(data, len(data))
    blobin = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blobout = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blobin), None, None, None, None, 0, ctypes.byref(blobout)):
        raise OSError("CryptUnprotectData 失败（要用和微信同一个 Windows 账号运行）")
    out = ctypes.string_at(blobout.pbData, blobout.cbData)
    ctypes.windll.kernel32.LocalFree(blobout.pbData)
    return out


def load_master_key() -> bytes:
    with open(WX_LOCAL_STATE, encoding="utf-8") as f:
        ls = json.load(f)
    ek = base64.b64decode(ls["os_crypt"]["encrypted_key"])
    if ek[:5] != b"DPAPI":
        raise SystemExit(f"密钥前缀异常: {ek[:5]!r}")
    return dpapi_unprotect(ek[5:])


def decrypt_value(key: bytes, blob: bytes) -> bytes:
    if blob[:3] in (b"v10", b"v11"):
        return AESGCM(key).decrypt(blob[3:15], blob[15:], None)
    if blob[:3] == b"v20":
        raise RuntimeError("v20 app-bound，需要管理员权限")
    return blob


def decode_text(v: bytes) -> str:
    for cut in (0, 32):                     # 新版 Chromium 有 32 字节 host 绑定前缀
        if len(v) <= cut:
            continue
        try:
            return v[cut:].decode("utf-8")
        except UnicodeDecodeError:
            continue
    return v.decode("utf-8", "replace")


# ------------------------------------------------------------------ 微信开关（仅回落用）
# 用 Win32 快照/终止进程，而不是 taskkill + 管道：
# 在受限环境（沙箱、某些终端）里子进程管道会被禁掉，tasklist 会静默失败。
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001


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


def _processes():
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
            name = entry.szExeFile.decode("mbcs", "replace")
            out.append((int(entry.th32ProcessID), name))
            ok = k32.Process32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def pids_by_name(name: str):
    low = name.lower()
    return [pid for pid, exe in _processes() if exe.lower() == low]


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


def tasklist_has(name: str) -> bool:
    return bool(pids_by_name(name))


def close_wechat() -> bool:
    procs = [p for p in ("Weixin.exe", "WeChat.exe") if tasklist_has(p)]
    if not procs:
        return False
    print(f"[!] Cookie 库被微信独占锁住，临时关掉微信（{', '.join(procs)}）")
    for p in procs:
        kill_by_name(p)
    for _ in range(20):
        if not any(tasklist_has(p) for p in ("Weixin.exe", "WeChat.exe")):
            break
        time.sleep(0.5)
    time.sleep(1.5)
    return True


def wechat_exe():
    for path in (r"E:\Program Files\WeChat 4\Weixin\Weixin.exe",
                 r"C:\Program Files\Tencent\Weixin\Weixin.exe",
                 r"C:\Program Files (x86)\Tencent\WeChat\WeChat.exe"):
        if os.path.exists(path):
            return path
    try:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    k = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                        name = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                        if any(s in name for s in ("微信", "WeChat", "Weixin")):
                            icon = str(winreg.QueryValueEx(sk, "DisplayIcon")[0])
                            icon = icon.strip('"').split(",")[0]
                            if os.path.exists(icon):
                                return icon
                    except OSError:
                        continue
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ 读库
def cookie_dbs():
    if not os.path.isdir(WX_PROFILES):
        return []
    out = []
    for prof in sorted(os.listdir(WX_PROFILES)):
        db = os.path.join(WX_PROFILES, prof, "Network", "Cookies")
        if os.path.exists(db):
            out.append(db)
    return out


def _rows_from_conn(key, con):
    rows = []
    try:
        cur = con.execute("SELECT host_key,name,encrypted_value FROM cookies")
    except sqlite3.DatabaseError:
        return rows
    for domain, name, ev in cur:
        if "traceint" not in domain:
            continue
        try:
            rows.append((domain, name, decode_text(decrypt_value(key, ev))))
        except Exception:
            continue
    return rows


def scan_direct(key):
    """微信开着也能读：先用只读 URI，再退普通连接。返回 (rows, blocked_count)"""
    rows, blocked = [], 0
    for db in cookie_dbs():
        con = None
        for opener in (lambda p: sqlite3.connect(
                "file:" + p.replace("\\", "/") + "?mode=ro", uri=True, timeout=3),
                lambda p: sqlite3.connect(p, timeout=3)):
            try:
                con = opener(db)
                con.execute("SELECT 1 FROM cookies LIMIT 1")
                break
            except Exception:
                if con is not None:
                    con.close()
                con = None
        if con is None:
            blocked += 1
            continue
        try:
            rows.extend(_rows_from_conn(key, con))
        finally:
            con.close()
    return rows, blocked


def scan_copy(key):
    """回落到拷贝（微信必须已退出）"""
    rows, tmp = [], os.path.join(os.environ.get("TEMP", "."), "_push_session_ck.db")
    for db in cookie_dbs():
        copied = False
        for _ in range(6):
            try:
                shutil.copy2(db, tmp)
                copied = True
                break
            except Exception:
                time.sleep(1)
        if not copied:
            continue
        for suffix in ("-wal", "-shm"):
            if os.path.exists(db + suffix):
                try:
                    shutil.copy2(db + suffix, tmp + suffix)
                except Exception:
                    pass
        try:
            con = sqlite3.connect(tmp)
            rows.extend(_rows_from_conn(key, con))
            con.close()
        finally:
            for f in (tmp, tmp + "-wal", tmp + "-shm"):
                try:
                    os.remove(f)
                except OSError:
                    pass
    return rows


def read_cookies(key):
    """返回 (rows, wechat_was_closed)"""
    rows, blocked = scan_direct(key)
    if rows and not blocked:
        return rows, False
    if rows and blocked:                     # 部分 profile 读不到，但已经拿到 traceint
        return rows, False
    print("      直接读库失败，回落到拷贝模式")
    closed = close_wechat()
    rows = scan_copy(key)
    if closed:
        path = wechat_exe()
        if path:
            print("      重新拉起微信")
            subprocess.Popen([path])
    return rows, closed


# ------------------------------------------------------------------ Cookie 拼装
def build_cookie(rows) -> str:
    """traceint 下所有 cookie 都带上：只带 Authorization+wechatSESS_ID 会被判 40001。"""
    def prio(domain):
        return 0 if domain == "wechat.v2.traceint.com" else 1

    best = {}
    for domain, name, val in sorted(rows, key=lambda r: prio(r[0])):
        best.setdefault(name, val)
    order = [n for n in ("Authorization", "wechatSESS_ID", "SERVERID") if n in best]
    order += sorted(n for n in best if n not in order)
    return "; ".join(f"{k}={best[k]}" for k in order)


def jwt_claim(cookie, name):
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("Authorization="):
            tok = part.split("=", 1)[1]
            try:
                p = tok.split(".")[1]
                p += "=" * (-len(p) % 4)
                return json.loads(base64.urlsafe_b64decode(p)).get(name)
            except Exception:
                return None
    return None


def jwt_expire_at(cookie):
    exp = jwt_claim(cookie, "expireAt") or jwt_claim(cookie, "exp")
    return datetime.datetime.fromtimestamp(exp) if exp else None


# ------------------------------------------------------------------ 写凭据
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


def write_session_credential(cookie: str) -> None:
    payload = json.dumps({
        "cookie": cookie,
        "source": 1,
        "savedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "canAutoRestore": True,
    }, ensure_ascii=False, separators=(",", ":"))
    blob = payload.encode("utf-16-le")
    if len(blob) > 5120:
        raise SystemExit("会话数据超过 Windows 凭据管理器上限")
    buf = ctypes.create_string_buffer(blob, len(blob))
    cred = CREDENTIAL()
    cred.Type = 1
    cred.TargetName = "IGoLibrary-Ex.Session"
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
    cred.Persist = 2
    cred.UserName = "IGoLibrary-Ex"
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0):
        raise SystemExit(f"写凭据失败，Win32 错误 {ctypes.GetLastError()}")


def restart_app():
    kill_by_name(APP_PROC)
    time.sleep(1.2)
    target = APP_LAUNCHER if os.path.exists(APP_LAUNCHER) else APP_EXE
    subprocess.Popen([target], cwd=os.path.dirname(target))


# ------------------------------------------------------------------ 验证
def validate(cookie: str) -> bool:
    body = json.dumps({"operationName": "list", "query": LIST_QUERY,
                       "variables": {}}).encode()
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "User-Agent": UA, "Referer": REFERER, "Origin": ORIGIN,
        "Content-Type": "application/json", "Cookie": cookie,
        "app-version": APP_VERSION,
    })
    ctx = ssl.create_default_context()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                         urllib.request.HTTPSHandler(context=ctx))
    try:
        with opener.open(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        print(f"[验证] 请求失败：{e}")
        return False
    if d.get("errors"):
        print("[验证] 服务端报错：", d["errors"][0].get("msg") or d["errors"][0])
        return False
    libs = ((d.get("data") or {}).get("userAuth") or {}).get("reserve", {}).get("libs")
    if not libs:
        print("[验证] libs 为空：会话失效，或账号没绑定学校")
        return False
    print(f"[验证] OK，可预约场馆 {len(libs)} 个：")
    for x in libs:
        print(f"       {str(x.get('lib_id')):<8} {x.get('lib_name'):<16} "
              f"空位 {((x.get('lib_rt') or {}).get('seats_has'))}")
    return True


# ------------------------------------------------------------------ 新鲜度
def load_last_exp():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f).get("expireAt")
    except Exception:
        return None


def save_last_exp(exp):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"expireAt": exp, "savedAt": datetime.datetime.now().isoformat()},
                      f, ensure_ascii=False)
    except Exception:
        pass


def wait_for_new_jwt(key, old_exp_ts, seconds: int):
    """盯着库，直到 Authorization 的 expireAt 比旧的大（说明微信重新授权了）"""
    deadline = time.time() + seconds
    last_note = 0
    while time.time() < deadline:
        rows, _ = scan_direct(key)
        cookie = build_cookie(rows) if rows else ""
        exp = jwt_expire_at(cookie) if cookie else None
        if exp and exp.timestamp() > old_exp_ts + 1:
            return cookie, exp
        left = int(deadline - time.time())
        if left // 10 != last_note // 10:
            last_note = left
            print(f"      等待中… 还剩 {left} 秒（请在手机/电脑微信里重新打开"
                  f"「东北农业大学图书馆 → 服务 → 座位预约」，必要时等旧 JWT 过期后再打开）")
        time.sleep(3)
    return None, None


# ------------------------------------------------------------------ 主流程
def main() -> int:
    ap = argparse.ArgumentParser(description="刷新 IGoLibrary-Ex 会话")
    ap.add_argument("--wait", type=int, default=0, metavar="SEC",
                    help="JWT 没变化/快过期时最多等待多少秒，等你重新授权")
    ap.add_argument("--no-restart", action="store_true", help="不重启抢座软件")
    ap.add_argument("--no-validate", action="store_true", help="跳过联网验证")
    ap.add_argument("--force-refresh", action="store_true", help="不管新旧都推送")
    a = ap.parse_args()

    out_cookie = os.path.join(data_dir(), "cookie.txt")

    print("[1/5] 读取微信 Cookie 库（优先不关微信）...")
    key = load_master_key()
    rows, _closed = read_cookies(key)
    if not rows:
        print("[!] 没找到 traceint Cookie。请先在微信里打开一次")
        print("    「东北农业大学图书馆」公众号 → 服务 → 座位预约")
        return 3

    cookie = build_cookie(rows)
    for need in ("Authorization=", "wechatSESS_ID="):
        if need not in cookie:
            print(f"[!] 没解到 {need.strip('=')}，这份 Cookie 用不了")
    try:
        with open(out_cookie, "w", encoding="utf-8") as f:
            f.write(cookie)
    except OSError as e:
        print(f"      [!] 写不进 {out_cookie}（{e}），不影响后续，只是无法留档")
        out_cookie = "(未落盘)"
    exp = jwt_expire_at(cookie)
    print(f"      命中 {len(rows)} 条，已写入 {out_cookie}（{len(cookie)} 字符）")

    # -- 新鲜度判断 ---------------------------------------------------
    old = load_last_exp()
    left_min = (exp - datetime.datetime.now()).total_seconds() / 60 if exp else -1
    if exp:
        print(f"[2/5] JWT 到期：{exp:%Y-%m-%d %H:%M:%S}（约 {left_min:.0f} 分钟后）")
    else:
        print("[2/5] 解不出 JWT 到期时间")

    unchanged = bool(old and exp and old == exp.isoformat())
    if unchanged and left_min < 10:
        print("      注意：这就是上一次那份 JWT。traceint 只在")
        print("      「微信授权那一刻」签发 JWT，打开座位页只会换 wechatSESS_ID，")
        print("      不会续期；要换新的得等旧 JWT 过期后重新打开页面（或重新授权）。")

    # -- 过期就不再往软件里推，避免把软件踢成"未登录" ---------------------
    if left_min < 0 and not a.force_refresh:
        print("[!] 这份 JWT 已经过期了（微信里也一样过期），推给软件只会显示未登录。")
        if a.wait > 0:
            cookie2, exp2 = wait_for_new_jwt(key, exp.timestamp() if exp else 0, a.wait)
            if cookie2:
                cookie, exp = cookie2, exp2
                with open(out_cookie, "w", encoding="utf-8") as f:
                    f.write(cookie)
                left_min = (exp - datetime.datetime.now()).total_seconds() / 60
                print(f"      拿到新 JWT：{exp:%Y-%m-%d %H:%M:%S}（约 {left_min:.0f} 分钟）")
            else:
                print("      没等到新 JWT。请现在去微信里重新打开一次")
                print("      「东北农业大学图书馆 → 服务 → 座位预约」（会重新授权换新 JWT），")
                print("      然后立刻再双击一次 刷新抢座会话。")
                return 6
        else:
            print("      请去微信里重新打开一次「服务 → 座位预约」换新 JWT，")
            print("      或者在双击的 bat 里带 --wait 240 让它自己等。")
            return 6

    if left_min < 1 and a.wait > 0 and not a.force_refresh:
        cookie2, exp2 = wait_for_new_jwt(key, exp.timestamp() if exp else 0, a.wait)
        if cookie2:
            cookie, exp = cookie2, exp2
            with open(out_cookie, "w", encoding="utf-8") as f:
                f.write(cookie)
            left_min = (exp - datetime.datetime.now()).total_seconds() / 60
            print(f"      拿到新 JWT：{exp:%Y-%m-%d %H:%M:%S}（约 {left_min:.0f} 分钟）")
        else:
            print("      等不到新 JWT，先按现有的推（有效期内仍可用）")

    print("[3/5] 写入 Windows 凭据管理器 IGoLibrary-Ex.Session ...")
    write_session_credential(cookie)
    save_last_exp(exp.isoformat() if exp else None)

    if not a.no_restart:
        print("[4/5] 重启抢座软件（启动即自动恢复会话）...")
        restart_app()
        time.sleep(8)
    else:
        print("[4/5] 已跳过重启（需要重启软件才会生效）")

    ok = True
    if not a.no_validate:
        ok = validate(cookie)

    print()
    if ok:
        print("完成：抢座软件已登录。")
        if exp:
            print(f"有效期到 {exp:%H:%M:%S}，抢座请在这个时间之内点开始；")
            print("过期后先在微信里重新打开一次「服务 → 座位预约」再跑本脚本。")
    else:
        print("没通过验证：这份会话多半已被顶掉。")
        print("在微信里重新打开一次「服务 → 座位预约」，然后加 --wait 300 再跑：")
        print("    刷新抢座会话.bat 会带着这个参数")
    return 0 if ok else 5


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        raise SystemExit(130)
