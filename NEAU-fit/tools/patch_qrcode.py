#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 IGoLibrary-Ex 里那张"假二维码"换成可扫描的说明卡
=====================================================
上游 IGoLibrary-Ex v1.0.3 的 Assets.qrcode.png 是一张 AI 生成的装饰图
（不是可解码二维码：模块网格非法、斜向渐变），导致"扫码取 Cookie"永远走不通。
本脚本把 DLL 里内嵌的那张 PNG 原位替换成一张真二维码（内容是四步取链接指引），
并同步 update-manifest.json 里该 DLL 的 SHA-256，避免启动器判包损坏。

用法：
    python patch_qrcode.py                    # 默认打补丁到 E:\\Applicatiom\\IGoLibrary-Ex\\app
    python patch_qrcode.py --app-dir "D:\\xxx\\app"
    python patch_qrcode.py --revert           # 从 .bak 还原
    python patch_qrcode.py --save-qr qr.png   # 顺手导出新二维码图片看看

原理：
    .NET 单文件资源在 DLL 里以 [uint32 长度][PNG 原始字节] 存放，
    因此可以"长度前缀 + 数据 + 零填充"原位改写，不需要重编译。
"""

import argparse
import base64
import hashlib
import json
import os
import struct
import shutil
import sys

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
PNG_SIG = b"\x89PNG\r\n\x1a\n"

# 520x520 真二维码，内容是"扫码无效时按以下步骤取授权链接…"，ECC=M
NEW_PNG = base64.b64decode("""
iVBORw0KGgoAAAANSUhEUgAAAc4AAAHOCAAAAAA0jbZsAAALjUlEQVR4nO2dwY7kNgwF7SD//8vOYXIwQIh5kjxZoFR1Wrhl
WTMF9XDZFPt+LuHw159egHyJOlGoE4U6UagThTpRqBOFOlGoE4U6UagThTpRqBOFOlGoE4U6UagThTpRqBOFOlGoE4U6UagT
hTpRqBOFOlGoE4U6UagThTpRqBOFOlGoE4U6UagTxd/JoDue7hnc+wQzP+310ch+nrqGup7+p3s+nWf2rtFKRrg7UagThTpR
qBOFOs+LbJPIqkZoNQ4czVPHJE8crfBuV1gjzCQS3p+nrrBeH5FHv+5OFOpEoU4U6kShzlMj2yuOP99jkixlHrnV8aOcavL0
PoK9gmxznj3uc9f13v7pI9ydKNSJQp0o1IlCnWdHtjnviHGU28xjuSTGe8rM+5/7J7FxvWs2Hv4KdycKdaJQJwp1olAnil+M
bPvP8a84mzqarc5QSe7qs6+j2olrcubZ/O0a7k4U6kShThTqRKHOsyPbPB6bzaDWqoDkHFl+/usa5JDfjOafrVjoo/qdvHSP
uxOFOlGoE4U6Uajz1Mh2thr2fVd/cqqPcpMIczR/fpIriWDze/OzbO8r+7g7UagThTpRqBOFOs+LbL/63LyPA9/kMeFO5raS
xKjfngX7tibB3YlCnSjUiUKdKNR5aj/bPIZMutfmPcFG15M85x3MlozpO4DNzr/WTTfB3YlCnSjUiUKdKNSJ4s5jp9kq074y
Ns95JhF1spL9Z83WTqzNmUf7FXcnCnWiUCcKdaJQ56mR7X9MtB2z7ZzP6sfnK7w2Ytr3lfrEtd/zbBcFdycKdaJQJwp1olAn
isXItq+VnY1y+2gweVYy/x3P3EekyatrnXVnn1Vxd6JQJwp1olAnCnWi+KAaoZLMmfQWSJ4+G7Ve8ZXro/h5NFudob+S4O5E
oU4U6kShThTqPC+yTaLK36iGzTsMJHHpFeeHK0mF8Gzn29neueZsj8M3WxTqRKFOFOo8O2e7FoOtfQNCHX99dNfTrnD2KZVk
tXk9cD/+jbsThTpRqBOFOlGoE8ViZDt7Pak3qPdWdqoUZpmNPL+dIa+UeOPuRKFOFOpEoU4U6jy1n+3oSp7Frf1sky6y7/H5
ybU7XmHS36BGlfs1t8k5uNnI3N2JQp0o1IlCnSjUiWLxO8hmI7fRvWuVCf2rdxmZZIzzXPTo1fwcXH7XbObZ3YlCnSjUiUKd
KNSJYvEE2ex5q7Xa0a96GuQ50hFr58KSOb/F3YlCnSjUiUKdKNR5Xs62MtuTarbCts/3jmbu4+rZzmAjRjUDozqKOmZ072wl
c8XdiUKdKNSJQp0o1IliMbJNcpV9nnMU0eVnxOoannbm0Wz7FcJrvRry30yOuxOFOlGoE4U6Uajz7O8g2+9a0I+frU3NZ3iT
xL3J9Tf52bHr12Zwd6JQJwp1olAnCnWiWMzZrnXfmu1zW581G4s+g1X14/tqgYRRFcTo6fWKXb/EN1sW/u1EoU4U6jz1BFme
S/y9b0PIc6p3vIb+iZX8zFo/5/4Ju4q7E4U6UagThTpRqPPsaoR/b4tHJhHdWpQ4ex7tjle1X5kwmrPOcG2Mqbg7UagThTpR
qBOFOlEsflPDft+tfkyS3U3i26ddQ/7cOn50ZXTv9WlWeYS7E4U6UagThTpRqBPFVtevtT6uycx594N619OuZ9SHIckkz/b+
nc27rnUhe+PuRKFOFOpEoU4U6jw7sq1no5L4NulPm8TGsznV69NzYXmdcJ6VTbrsvl/tcXeiUCcKdaJQJwp1nhrZJt9E0LP2
af4o9lurRO3zwPdH3Rvq+PeVUQS7dsLujbsThTpRqBOFOlGoE8ViP9v/5+TU89G9a31xr7hiYe1MXF7Zaz/bQ/HNFoU6UagT
hTpP7fo1y+x3K6x1vvpqbWskHXHXeuGu4e5EoU4U6kShThTqPK8aYS07unYqKq81TSpUn8HaZjt3za5tvyuCXb/EN1sW/u1E
oU4U6jy161cf1/WnydZO+uenz95X7nJ9VBlbz8HNRq3JPD07v5mKuxOFOlGoE4U6Uajz7JxtUh06mmF0lirhq/Ni16dR62zO
du2nsM72UHyzRaFOFOpEoU4Ui9+uu1Y7mlei9pFhUpd7x+vJVzgi6Z+w87vKcXeiUCcKdaJQJwp1nn2CLKloTc6C5T0Q6nP7
lazVtVZ2fqL6as5OfYK7E4U6UagThTpRqPPsnO37Ss9aF6zRc/s15B20dro3XL/cSWw0vt41wt2JQp0o1IlCnSjUefZ3kOUV
BbN53dlOuUnHrbvMkHdXGI3/NsodXamrSnB3olAnCnWiUCcKdZ76TQ15961+hr6eYbbHV85TnjVa4c48X/Wttc5WfLNl4d9O
FOpEoc5Tu36NyD9J3++x8J5/ts62kp8XyzvlVpIqjtk4f4S7E4U6UagThTpRqPPsnO1OlnV0ffbKtRSF3oN/X8H8s5UGebRc
X82fVXF3olAnCnWiUCcKdZ5aZ9tHVmuVA33MlkTOs/nbH55P+5LlFQijOfdrLX5wd6JQJwp1olAnCnWeGtnOZjV3TpwlK0lO
kD2DK/lsVzDDaIWj8bNxcp5Xd3eiUCcKdaJQJwp1nt3P9pqsOF3ruzV7Dmu/o9c9uPc9Mnni7Mmv2W5gPe5OFOpEoU4U6kSh
ThSL1Qh9z67ZattrqaIgX9vTrqSOqSNnc6qzede1bHPF3YlCnSjUiUKdKNSJYusE2ZvZT/PXagbq+NkTZ9d2Je1+FD2699rO
A7s7UagThTpRqBOFOs/+DrL9rrZ1zlnWupA97XPz7mFJpJrkn+tqk3X2uDtRqBOFOlGoE4U6z66z7cfnn9Qn8d7Oua3r11ay
lgdOXq1r69dfcXeiUCcKdaJQJwp1nlqN8O8N7atfncYazTl7Hm0/t1zJK4Rn/xcwWpXVCIfimy0KdaJQJwp1nnqCrJJkGvfr
VEfXZ0+c3e29a/3E6szJb+D3cHeiUCcKdaJQJwp1oviVnG0yQ97va/ZM1tNeSdZWn7JfF5FUJvSzWY1wHL7ZolAnCnWiUCeK
xX62lbWOAXmWtZ8tWc8zuJKf7Vojr6fdqUP4wd2JQp0o1IlCnSjUiWKx61e9/ma2G+1ObJlU4T7lel4Zm/cWm+2Htt8JreLu
RKFOFOpEoU4U6kSxWGf7jtBmT3XVCO2rnrQ9/dpGa8grckcz9+O/iml/cHeiUCcKdaJQJwp1nv0dZDU+nI1IK7O9sNZi2mdj
niS+zc+ajeLb0ROtsz0U32xRqBOFOlGo8+xvahhdqeP3T3vt1Oten/bg6usWZvszJL/J2R5iP7g7UagThTpRqBOFOs+us93p
4Fpny+PGN2t39eTR5uy9+yup10e4O1GoE4U6UagThTrP7voVTfr6d36qq7J28usezFDn6Z9eV5LH9mv/C8hzvyPcnSjUiUKd
KNSJQp3n1dnmWcedM2WjuC7JoPYrvNvn5lFufrYrr5LNK28T3J0o1IlCnSjUiUKdZ58gGzGKM/vMZBIZJv0Eep5g/uQUWx9L
r52e6yP22fjW3YlCnSjUiUKdKNR5dtev/FPyPnoczbl22msUH97tPLXr1+jV/KdYq1vunztaYcXdiUKdKNSJQp0o1IlisZ/t
LDUy7DO3SQzcz38FGdckX9rf9VVFcR05utLj7kShThTqRKFOFOpE8fefimb7vrjXxmmsJ1hbkme+lmqGR/PMVjskq624O1Go
E4U6UagThTpRLPazzcckPQ3y6oKeZ2nNo3nyk1+z8+x0SOtxd6JQJwp1olAnCnWemrPNz0bl1aFrp7R2nnK3s81mU/uodf+n
68/ZVdydKNSJQp0o1IlCnSh+pZ+t/CncnSjUiUKdKNSJQp0o1IlCnSjUiUKdKNSJQp0o1IlCnSjUiUKdKNSJQp0o1IlCnSjU
iUKdKNSJQp0o1IlCnSjUiUKdKNSJQp0o1IlCnSjUiUKdKNSJQp0XiX8AcHvtwmG/kb8AAAAASUVORK5CYII=
""")


OLD_TEXT = "在微信内长按识别下方授权二维码，完成授权后复制包含 code 的链接，返回本页提交到电脑端。"
NEW_TEXT = "长按下方二维码查看取链接步骤；或打开公众号-服务-座位预约，复制页面链接后粘贴到下方提交。"


def patch_instruction_text(data: bytearray) -> bool:
    """手机页那句引导文案也一起换掉（#US 堆里原位等长替换）"""
    old = OLD_TEXT.encode("utf-16-le")
    new = NEW_TEXT
    if len(new) < len(OLD_TEXT):
        new += "\u3000" * (len(OLD_TEXT) - len(new))
    if len(new) != len(OLD_TEXT):
        print("      [!] 替换文案长度不等，跳过文案替换")
        return False
    idx = bytes(data).find(old)
    if idx < 0:
        print("      引导文案不是已知版本，跳过文案替换")
        return False
    data[idx:idx + len(old)] = new.encode("utf-16-le")
    print(f"      已替换手机页引导文案（偏移 {idx}）")
    return True


def find_embedded_pngs(data: bytes):
    """找 [uint32 length][PNG bytes]，并用 IEND 结尾做校验"""
    out = []
    i = 0
    while True:
        i = data.find(PNG_SIG, i)
        if i < 0:
            return out
        if i >= 4:
            ln = struct.unpack("<I", data[i - 4:i])[0]
            end = i + ln
            if 1000 < ln <= len(data) - i and data[end - 8:end - 4] == b"IEND":
                out.append((i - 4, i, ln))
        i += 1


def patch(dll_path: str, revert: bool = False) -> int:
    bak = dll_path + BAK_SUFFIX
    if revert:
        if not os.path.exists(bak):
            print(f"[x] 没有备份：{bak}")
            return 1
        shutil.copy2(bak, dll_path)
        print(f"[√] 已从备份还原：{bak} -> {dll_path}")
        return 0

    if not os.path.exists(dll_path):
        print(f"[x] 找不到 {dll_path}")
        return 1

    data = bytearray(open(dll_path, "rb").read())
    cands = find_embedded_pngs(bytes(data))
    print(f"[1/3] 在 DLL 里找到 {len(cands)} 个内嵌 PNG 资源")
    if not cands:
        print("[x] 没找到内嵌 PNG，可能版本结构变了，放弃")
        return 1

    pre, start, ln = max(cands, key=lambda c: c[2])
    old = bytes(data[start:start + ln])
    print(f"      目标资源：偏移 {start}，原图 {ln} 字节，SHA1 {hashlib.sha1(old).hexdigest()[:12]}")

    changed = False
    if old == NEW_PNG:
        print("[√] 已经是修好的二维码，无需重复打补丁")
    else:
        if len(NEW_PNG) > ln:
            print("[x] 新二维码比原图大，无法原位替换")
            return 1
        if not os.path.exists(bak):
            shutil.copy2(dll_path, bak)
            print(f"[2/3] 已备份原文件：{bak}")
        else:
            print(f"[2/3] 备份已存在：{bak}")
        data[pre:pre + 4] = struct.pack("<I", len(NEW_PNG))
        data[start:start + len(NEW_PNG)] = NEW_PNG
        for k in range(start + len(NEW_PNG), start + ln):
            data[k] = 0
        changed = True
        print(f"[3/3] 已写入新二维码（{len(NEW_PNG)} 字节，尾部零填充 {ln - len(NEW_PNG)} 字节）")

    if patch_instruction_text(data):
        changed = True
    if changed:
        with open(dll_path, "wb") as f:
            f.write(data)

    # 同步清单哈希
    app_dir = os.path.dirname(dll_path)
    mp = os.path.join(app_dir, MANIFEST)
    if os.path.exists(mp):
        try:
            doc = json.load(open(mp, encoding="utf-8"))
            sha = hashlib.sha256(open(dll_path, "rb").read()).hexdigest()
            size = os.path.getsize(dll_path)
            changed = False
            for item in doc.get("files", []):
                if item.get("path") == DLL_NAME:
                    item["sha256"] = sha
                    item["size"] = size
                    changed = True
            if changed:
                with open(mp, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, indent=2)
                print(f"      已同步 {MANIFEST} 中的哈希：{sha[:16]}…")
        except Exception as e:
            print(f"      [!] 更新 {MANIFEST} 失败（不影响运行）：{e}")
    print("[√] 完成，重启软件后新的二维码生效")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="替换 IGoLibrary-Ex 内置的假二维码")
    ap.add_argument("--app-dir", default=None, help="软件 app 目录（默认自动查找）")
    ap.add_argument("--revert", action="store_true", help="从 .bak 还原")
    ap.add_argument("--save-qr", metavar="PATH", help="把新二维码导出成 PNG")
    a = ap.parse_args()

    if a.save_qr:
        with open(a.save_qr, "wb") as f:
            f.write(NEW_PNG)
        print(f"新二维码已导出：{a.save_qr}")

    app_dir = a.app_dir or resolve_app_dir(DEFAULT_APP)
    print(f"软件目录：{app_dir}")
    return patch(os.path.join(app_dir, DLL_NAME), a.revert)


if __name__ == "__main__":
    sys.exit(main())
