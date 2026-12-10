#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GetTraceIntCookie —— 从微信（xwechat 4.x）内置浏览器解密出 TraceInt 图书馆座位系统的会话 Cookie。

原理:
    微信 Windows 版的公众号/网页容器是 Chromium 内核，Cookie 存在
        %APPDATA%\\Tencent\\xwechat\\radium\\web\\profiles\\<profile>\\Network\\Cookies
    Cookie 用 AES-256-GCM 加密（值前缀 v10/v11），密钥由 DPAPI 保护，放在
        %APPDATA%\\Tencent\\xwechat\\radium\\web\\Local State
    本机同一用户即可解出。

用法:
    python get_cookie.py                      # 抓 Cookie 并验证
    python get_cookie.py --libid 126521       # 顺带定位场馆名
    python get_cookie.py --all                # 输出全部 traceint cookie（含统计类）
    python get_cookie.py --clip               # 抓到后自动复制到剪贴板
    python get_cookie.py --out D:\\ck.txt      # 指定输出文件

注意:
    运行前请完全退出微信（托盘图标右键 -> 退出），否则 Cookies 文件被独占锁住。
"""

import os
import sys
import json
import base64
import ctypes
import shutil
import sqlite3
import argparse
import subprocess
import urllib.request
import ssl
from ctypes import wintypes

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    print("缺少依赖 cryptography，请先执行:  pip install cryptography")
    raise SystemExit(1)

WX_ROOT = os.path.join(os.environ.get("APPDATA", ""), "Tencent", "xwechat", "radium", "web")
WX_PROFILES = os.path.join(WX_ROOT, "profiles")
WX_LOCAL_STATE = os.path.join(WX_ROOT, "Local State")

API_HOST = "wechat.v2.traceint.com"
API_URL = f"https://{API_HOST}/index.php/graphql/"
ORIGIN = "https://web.traceint.com"
REFERER = "https://web.traceint.com/"
APP_VERSION = "2.2.5"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/81.0.4044.138 Safari/537.36 "
    "NetType/WIFI MicroMessenger/7.0.20.1781(0x6700143B) "
    "WindowsWechat(0x63090719) XWEB/8391 Flue"
)

# 只有这三个是真正需要的；其余是统计/风控噪声
ESSENTIAL = ("wechatSESS_ID", "Authorization", "SERVERID")

LIST_QUERY = (
    "query list { userAuth { reserve { libs(libType: -1) "
    "{ lib_id lib_name is_open lib_rt { seats_has } } } } }"
)


# ---------------------------------------------------------------- DPAPI
class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_unprotect(data: bytes) -> bytes:
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        raise OSError("CryptUnprotectData 失败（需要与微信同一 Windows 用户）")
    out = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return out


def load_master_key() -> bytes:
    if not os.path.exists(WX_LOCAL_STATE):
        raise SystemExit(f"找不到微微信数据目录: {WX_LOCAL_STATE}")
    with open(WX_LOCAL_STATE, encoding="utf-8") as f:
        ls = json.load(f)
    ek = base64.b64decode(ls["os_crypt"]["encrypted_key"])
    if ek[:5] != b"DPAPI":
        raise SystemExit(f"密钥前缀异常: {ek[:5]!r}")
    return dpapi_unprotect(ek[5:])


def decrypt_value(key: bytes, blob: bytes) -> bytes:
    if blob[:3] in (b"v10", b"v11"):
        nonce, ct, tag = blob[3:15], blob[15:-16], blob[-16:]
        return AESGCM(key).decrypt(nonce, ct + tag, None)
    if blob[:3] == b"v20":
        raise RuntimeError("v20 app-bound，需要管理员权限")
    return blob


def decode_text(v: bytes) -> str:
    """新版 Chromium 在明文前塞了 32 字节 host 绑定哈希，剥掉再解码。"""
    for cut in (0, 32):
        if len(v) <= cut:
            continue
        try:
            return v[cut:].decode("utf-8")
        except UnicodeDecodeError:
            continue
    return v.decode("utf-8", "replace")


# ---------------------------------------------------------------- 抓取
def wechat_running() -> bool:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        out2 = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WeChat.exe", "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        return ("Weixin.exe" in out) or ("WeChat.exe" in out2)
    except Exception:
        return False


LOCKED = 0


def scan_cookies(key: bytes):
    """返回 [(domain, name, value, expires)]，只挑 traceint 相关域名。"""
    global LOCKED
    LOCKED = 0
    rows = []
    tmp = os.path.join(os.environ.get("TEMP", "."), "_traceint_ck_tmp.db")
    if not os.path.isdir(WX_PROFILES):
        raise SystemExit(f"找不到微信 profile 目录: {WX_PROFILES}")

    for prof in sorted(os.listdir(WX_PROFILES)):
        db = os.path.join(WX_PROFILES, prof, "Network", "Cookies")
        if not os.path.exists(db):
            continue
        try:
            shutil.copy2(db, tmp)
        except Exception:
            LOCKED += 1
            print(f"  [!] {prof}: Cookies 被占用")
            continue
        try:
            con = sqlite3.connect(tmp)
            for domain, name, ev, exp in con.execute(
                "SELECT host_key,name,encrypted_value,expires_utc FROM cookies"
            ):
                if "traceint" not in domain:
                    continue
                try:
                    val = decode_text(decrypt_value(key, ev))
                except Exception as e:
                    print(f"  [!] 解密失败 {domain}/{name}: {e}")
                    continue
                rows.append((domain, name, val, exp))
            con.close()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return rows


def pick(rows, wanted_all: bool) -> str:
    """按域名优先级挑 cookie，拼成请求头。"""
    def prio(domain: str) -> int:
        if domain == API_HOST:
            return 0
        if domain == ".traceint.com" or domain == "traceint.com":
            return 1
        if domain.endswith(".traceint.com"):
            return 2
        return 3

    best = {}
    for domain, name, val, _exp in sorted(rows, key=lambda r: prio(r[0])):
        if not wanted_all and name not in ESSENTIAL:
            continue
        best.setdefault(name, val)
    return "; ".join(f"{k}={v}" for k, v in best.items())


def jwt_expiry(cookie: str):
    for part in cookie.split("; "):
        if part.startswith("Authorization="):
            tok = part.split("=", 1)[1]
            try:
                payload = tok.split(".")[1]
                payload += "=" * (-len(payload) % 4)
                data = json.loads(base64.urlsafe_b64decode(payload))
                exp = data.get("expireAt") or data.get("exp")
                if exp:
                    import datetime
                    return datetime.datetime.fromtimestamp(exp)
            except Exception:
                return None
    return None


# ---------------------------------------------------------------- 验证
def _opener():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),   # 绕过系统代理（常被 Fiddler 残留坑掉）
        urllib.request.HTTPSHandler(context=ctx),
    )


def graphql(cookie: str, op: str, query: str, variables: dict):
    body = json.dumps(
        {"operationName": op, "query": query, "variables": variables}
    ).encode()
    req = urllib.request.Request(
        API_URL, data=body, method="POST",
        headers={
            "User-Agent": UA, "Referer": REFERER, "Origin": ORIGIN,
            "Content-Type": "application/json", "Cookie": cookie,
            "app-version": APP_VERSION,
        },
    )
    with _opener().open(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def validate(cookie: str, libid: str | None) -> bool:
    try:
        d = graphql(cookie, "list", LIST_QUERY, {})
    except Exception as e:
        print(f"[验证] 请求失败: {e}")
        return False

    if d.get("errors"):
        print("[验证] 服务端报错:", d["errors"][0].get("message"))
        return False

    libs = ((d.get("data") or {}).get("userAuth") or {}).get("reserve", {}).get("libs")
    if not libs:
        print("[验证] libs 为空：Cookie 可能失效，或账号未绑定学校")
        return False

    print(f"[验证] OK，可预约场馆 {len(libs)} 个")
    for x in libs:
        mark = "   <== 你指定的 libId" if libid and str(x.get("lib_id")) == str(libid) else ""
        print(f"       {x.get('lib_id'):<8} {x.get('lib_name')}{mark}")
    return True


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="从微信解密 TraceInt 会话 Cookie")
    ap.add_argument("--all", action="store_true", help="输出全部 traceint cookie")
    ap.add_argument("--libid", default=None, help="顺带确认某个场馆 id 是否存在")
    ap.add_argument("--out", default="cookie.txt", help="输出文件")
    ap.add_argument("--clip", action="store_true", help="抓到后复制到剪贴板")
    ap.add_argument("--no-validate", action="store_true", help="跳过联网验证")
    a = ap.parse_args()

    if wechat_running():
        print("[!] 检测到微信仍在运行，Cookies 文件会被独占锁住。")
        print("    请右键托盘图标 -> 退出微信，然后重新运行本脚本。")
        print("    （退出不会丢登录态，Cookie 已落盘）")
        return 2

    print("[1/4] 读取 DPAPI 主密钥 ...")
    key = load_master_key()

    print("[2/4] 扫描微信 cookie 库 ...")
    rows = scan_cookies(key)
    if not rows:
        if LOCKED:
            print("[!] Cookie 库被微信独占锁住 —— 请右键托盘图标完全退出微信，再运行一次。")
            print("    （退出微信不会丢登录态，Cookie 早已落盘）")
        else:
            print("[!] 没找到 traceint 相关 Cookie。先在微信里打开一次图书馆座位预约页面。")
        return 3

    print(f"[3/4] 命中 {len(rows)} 条:")
    for domain, name, val, _ in rows:
        shown = val if len(val) <= 48 else val[:44] + "..."
        print(f"      {domain:<28} {name:<46} = {shown}")

    cookie = pick(rows, a.all)
    if not cookie:
        print("[!] 没挑出可用 Cookie。")
        return 4

    with open(a.out, "w", encoding="utf-8") as f:
        f.write(cookie)
    print(f"[4/4] 已写入 {os.path.abspath(a.out)} （{len(cookie)} 字符）")

    exp = jwt_expiry(cookie)
    if exp:
        print(f"      预计有效期至: {exp:%Y-%m-%d %H:%M:%S}")

    ok = True
    if not a.no_validate:
        ok = validate(cookie, a.libid)

    if a.clip:
        try:
            subprocess.run("clip", input=cookie.encode("utf-16le"), check=True)
            print("      已复制到剪贴板，可直接粘进抢座软件")
        except Exception as e:
            print(f"      复制失败: {e}")

    print()
    print("=" * 68)
    print(cookie)
    print("=" * 68)
    return 0 if ok else 5


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        raise SystemExit(130)
