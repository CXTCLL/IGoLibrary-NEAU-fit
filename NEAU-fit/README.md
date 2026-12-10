# IGoLibrary-NEAU-fit

面向**东北农业大学（NEAU）**图书馆「座位预约」（traceint / 我去图书馆 平台）的抢座软件配套工具：
把微信里已经登录的会话搬进 `IGoLibrary-Ex`，顺手修掉它那张扫不出来的假二维码。

> 只处理**本机当前登录用户自己**的会话凭据，不涉及他人账号，也不需要绕过任何鉴权。

## 不想装 Python？直接用 exe

到 [Releases](https://github.com/CXTCLL/IGoLibrary-NEAU-fit/releases/latest) 下载
`NEAU-fit-v1.0.0-win64.zip`（或单个 `NEAU-fit.exe`），解压后：

- 双击 **`双击刷新会话.bat`**，或
- 命令行：`NEAU-fit.exe` / `NEAU-fit.exe check` / `NEAU-fit.exe patch` / `NEAU-fit.exe revert`

```
NEAU-fit.exe                  刷新会话（默认）
NEAU-fit.exe refresh --wait 240
NEAU-fit.exe check            体检
NEAU-fit.exe patch            打二维码补丁（幂等，自动备份）
NEAU-fit.exe revert           还原官方原版 DLL
```

exe 是 PyInstaller 单文件打包（约 13 MB，内置 Python 3.12 + cryptography），
首次运行可能被 SmartScreen 拦一下：`更多信息 → 仍要运行`。
自己从源码重新打包：`powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1`。
---

## 里面有什么

```
刷新抢座会话.bat          ← 日常就双击这一个
scripts/
  push_session.py         ← 主脚本：读微信 Cookie → 写会话 → 重启软件 → 验证
  get_cookie.py           ← 只导出 Cookie 到 cookie.txt（想手动粘贴时用）
  一键刷新会话.bat         ← 同上，脚本目录内自用
  一键获取Cookie.bat
tools/
  patch_qrcode.py         ← 把软件里那张"假二维码"换成可扫描的说明卡（可 --revert）
  check_install.py        ← 体检：补丁/清单/会话/微信库/依赖 一把过
docs/
  01-fake-qrcode.md       ← 假二维码的取证过程
  02-cookie-and-jwt.md    ← 为什么 40001、为什么"打开页面也不换 Cookie"
  03-faq.md               ← 常见问题
```

---

## 快速开始

1. 装 Python 3.10+（安装时勾 **Add python.exe to PATH**）
2. 微信里打开一次：「东北农业大学图书馆」公众号 → **服务** → **座位预约**
3. 双击 **`刷新抢座会话.bat`**

```
[1/5] 读取微信 Cookie 库（优先不关微信）...
      命中 9 条，已写入 ...\cookie.txt（830 字符）
[2/5] JWT 到期：2026-12-10 14:54:24（约 110 分钟后）
[3/5] 写入 Windows 凭据管理器 IGoLibrary-Ex.Session ...
[4/5] 重启抢座软件（启动即自动恢复会话）...
[验证] OK，可预约场馆 12 个：
       126493 140自习室 … 126563 524自习室 …
完成：抢座软件已登录。
```

`Authorization` 是 30 分钟一次的 JWT，**抢座前现刷**，别提前几小时。

---

## 原理一句话版

| 环节 | 做法 |
|---|---|
| 取 Cookie | 微信 4.x 的公众号容器是 Chromium，Cookie 用 AES-256-GCM 加密、主密钥由 DPAPI 保护。同一 Windows 用户可直接解开 `%APPDATA%\Tencent\xwechat\radium\web\profiles\*\Network\Cookies` |
| 塞给软件 | 写进 Windows 凭据管理器的 `IGoLibrary-Ex.Session`（JSON：`cookie/source/savedAt/canAutoRestore`），软件启动即 `RestoreAsync` 自动恢复，不用手贴 |
| 修二维码 | 上游 `Assets.qrcode.png` 是装饰图；DLL 里资源以 `[uint32 长度][PNG]` 存放，可原位等长改写（PNG + 那句引导文案），再同步 `update-manifest.json` 的哈希，启动器就不会判包损坏 |

细节与证据：[`docs/01-fake-qrcode.md`](docs/01-fake-qrcode.md)、[`docs/02-cookie-and-jwt.md`](docs/02-cookie-and-jwt.md)。

---

## 命令

```powershell
python scripts\push_session.py                 # 全自动
python scripts\push_session.py --wait 240      # JWT 过期时最多等 240 秒，等你重新授权后自动接管
python scripts\push_session.py --no-restart    # 只刷 Cookie，不动软件
python scripts\push_session.py --no-validate   # 校园网验证接口不通时跳过验证
python scripts\get_cookie.py --all             # 只导出 Cookie，手动粘贴
python tools\patch_qrcode.py                   # 打二维码补丁（自动备份 + 改清单哈希）
python tools\patch_qrcode.py --revert          # 还原官方原版 DLL
python tools\patch_qrcode.py --save-qr qr.png  # 导出新二维码看看
python tools\check_install.py                  # 体检
```

退出码：`0` 成功 ｜ `3` 没找到 Cookie ｜ `5` 验证失败 ｜ `6` JWT 过期（没推给软件）

---

## 前置条件

- Windows（凭据管理器 + DPAPI 依赖）
- 微信 4.x（`Weixin.exe`，老的 `WeChat.exe` 目录结构不同）
- `IGoLibrary-Ex` v1.0.3，默认装在 `E:\Applicatiom\IGoLibrary-Ex\app`
  （换路径：`--app-dir`，或改 `scripts/push_session.py` 顶部的 `APP_DIR`）

## 安全

- `cookie.txt` 里是**可直接登录的会话**，等同密码；本仓库 `.gitignore` 已排除它
- 脚本不联网（除最后一步 GraphQL 验证）；不上报任何数据
- 只解本机当前用户的凭据，不做任何越权操作

## 免责

仅供个人在本人账号上自动化自己的座位预约。学校规则、预约频率与后果自行把握。
`patch_qrcode.py` 只改本机安装文件并留 `.bak-1.0.3` 备份，随时 `--revert`。

## 许可

本仓库脚本 MIT。`IGoLibrary-Ex` 是 [EJianZQ/IGoLibrary](https://github.com/EJianZQ/IGoLibrary) 的项目，
本仓库不包含其二进制，只在本地对它打补丁。
