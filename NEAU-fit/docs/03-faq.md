# 常见问题

**Q：双击 bat 一闪而过 / 报 `'1' 不是内部或外部命令`**
旧版 bat 里写了中文，cmd 按 GBK 解析 UTF-8 会把 `cd /d "..."` 吃掉，于是 python 在错误目录里找脚本。
本仓库的 bat 全部是**纯 ASCII**（0 个非 ASCII 字节），中文提示都交给 python 输出。

**Q：`push_session.py not found`**
bat 会先找同目录的 `scripts\push_session.py`，找不到才用绝对路径兜底。
如果你把 bat 单独复制到别处，请连 `scripts` 目录一起放，或改 bat 里的 `SCRIPTS` 路径。

**Q：`WinError 32` / 提示 Cookies 被占用**
微信正拿着库（有未提交事务）。脚本会自动 `taskkill` 微信 → 读库 → 把微信重新拉起来；
不想让它动微信就自己先托盘退出微信，再跑脚本。

**Q：解出来是乱码**
新版 Chromium 在明文前塞了 32 字节 host 绑定哈希，脚本会自动 `[32:]` 再试，若仍异常请贴输出。

**Q：`v20 app-bound，需要管理员权限`**
微信升级成了 app-bound 加密。用管理员权限跑；仍失败就换浏览器 CDP 或抓包方案。

**Q：Cookie 抓到了，软件还是说无效**
1. 先看 JWT 到期时间（脚本第 2 步会打），是不是已经过期
2. 再看是不是少了 `SERVERID`（脚本会带上全量 Cookie）
3. 检查系统代理是不是指着死端口（Fiddler 残留）：
   ```powershell
   Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" | Select ProxyEnable,ProxyServer
   ```

**Q：一会儿又失效**
JWT 30 分钟。抢座前现刷，别提前几小时。脚本的 `--wait 240` 可以临阵等你重新授权。

**Q：在微信里重新登录了一次，旧 Cookie 就废了**
会顶掉旧 session。抓完别在那个微信里再点登录。

**Q：软件提示「更新」会把补丁覆盖掉吗**
会。更新包会整体替换 `app` 目录，所以更新后需要再跑一次
`python tools\patch_qrcode.py`（脚本是幂等的，跑两次也不会出问题）。
会话不受影响（存在凭据管理器里），但更新后建议再 `刷新抢座会话.bat` 一次。

**Q：怎么回滚二维码补丁**
`python tools\patch_qrcode.py --revert`（用同目录的 `.bak-1.0.3`）。

**Q：能用在别的学校吗**
可以。traceint（我去图书馆）平台的学校通用，改 `scripts/push_session.py` 顶部的
`API_URL / ORIGIN / APP_VERSION` 和 `cookie_dbs()` 里的域名过滤即可。
注意不同学校的入口公众号不同，Cookie 的 host 也可能变。

**Q：会被学校发现吗**
脚本只复用你自己的浏览器会话，不伪造、不并发轰接口；但预约频率、取消次数这些仍受学校规则约束，
自己把握（部分学校对频繁改约有限制）。

**Q：能定时跑吗**
可以配合 Windows 任务计划程序，但 JWT 只有 30 分钟，意义不大；
建议把 `刷新抢座会话.bat` 固定在任务栏，抢座前点一下。
