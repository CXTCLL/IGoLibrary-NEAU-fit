# 那张「微信授权二维码」是假的（取证）

## 结论

`IGoLibrary-Ex v1.0.3` 内置的 `Assets/qrcode.png`（登录授权快传页面里让你"长按识别"的那张）
**不是可解码的二维码**，而是一张 AI 生成的装饰图。所以「扫码获取 Cookie」这条路从设计上就不可能成功。

## 证据

1. **和上游仓库里的原件逐字节相同**
   - 本机 `IGoLibrary.Ex.Desktop.dll` 里内嵌的资源 SHA-256：
     `9aef904d5110016f23290086cb9e3f729915d9b5e48ed7e24b393d09de0f7699`
   - git blob SHA1 `c49afe89efdbda9cfef10f12ff7a1dc7bc447975`
     = GitHub 上 `IGoLibrary-Ex/src/IGoLibrary.Ex.Desktop/Assets/qrcode.png`
   - 即：不是下载/解压损坏，是作者原样打包的图

2. **解不出来**（ZXing.Net 0.16.9，多种预处理都试过）

   | 处理 | 结果 |
   |---|---|
   | 原图直接解 | null |
   | 二值化（阈值 160） | null |
   | 加白边 16/32/48/60/80 px + 2~4 倍放大 | null（只有一次把 QR 的定位图形误判成 UPC-E，读出乱码 `15710895`） |

3. **几何上也不成立**
   - 内容区 382×382 px，Finder 外圈 31 px = 7 模块 → 模块 ≈ 4.43 px
   - 382 ÷ 4.43 ≈ **86.2 模块**，而二维码合法边长只能是 `21 + 4k`（21, 25, …, 89, 93 …），86 不存在
   - 同行 run-length 混着 4/8/13/17 px，同一模块宽度对不上

4. **配色不对**
   - 596 种颜色、平滑斜向渐变（从 `#407CC3` 到更浅的蓝）
   - 正常生成的二维码是二值黑/白（本项目的动态二维码就是纯黑 `#000000`）

## 附带发现：静态二维码这条路本来就走不通

即使换成"真二维码"，让它指向 traceint 授权入口也没用。实测：

```bash
# 带完整微信 UA，直接访问授权入口（没有 code 参数）
curl 'https://wechat.v2.traceint.com/index.php/urlNew/auth.html?r=https%3A%2F%2Fweb.traceint.com%2Fweb%2Findex.html&state=1'
# -> HTTP 200，页面正文：微信授权码获取失败,请重新点击微信菜单
```

- 不会 302 到 `open.weixin.qq.com/connect/oauth2/authorize`
- 页面里 `IS_LOGIN = false`，也没有 appid / OAuth 链接

原因：授权 `code` 只能由**公众号菜单那次跳转**带出来（菜单 URL 是微信侧的网页授权入口）。

## 修法

`tools/patch_qrcode.py`：把 DLL 里内嵌的那张 PNG 原位替换成**真二维码**
（内容就是四步取链接指引，520×520，ECC=M），同时把手机页那句文案换成一致的说明，
再同步 `update-manifest.json` 里该 DLL 的 SHA-256。

```
[1/3] 在 DLL 里找到 1 个内嵌 PNG 资源
      目标资源：偏移 879246，原图 17718 字节，SHA1 49b101051d3d
[2/3] 已备份原文件：…\IGoLibrary.Ex.Desktop.dll.bak-1.0.3
[3/3] 已写入新二维码（3014 字节，尾部零填充 14704 字节）
      已替换手机页引导文案（偏移 2128385）
      已同步 update-manifest.json 中的哈希：a940fd31232d600a…
```

原理：.NET 的内嵌资源在 DLL 里就是 `[uint32 length][原始字节]`，长度前缀由读取方使用，
所以"改长度 + 换数据 + 尾巴补零"即可，不需要重编译，文件总大小不变（2325504 字节）。

验证：脚本在官方原版 DLL 上跑完后，产物 SHA-256 与线上使用的补丁版**完全一致**
（`a940fd31232d600ad089dcf97052676feae00381d2e53cf53ddd2f04db73bee7`），
`--revert` 可一键回滚。
