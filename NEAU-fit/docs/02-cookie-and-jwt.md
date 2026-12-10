# Cookie / JWT / 40001：实测记录

## 一句话

`Authorization` 是 30 分钟死期的 JWT，只在**微信授权那一刻**签发；
在公众号里重新打开「座位预约」只会轮换 `wechatSESS_ID` / `SERVERID`，**不会续 JWT**。
JWT 一过期，平台自己就回 40001 —— 这就是「Cookie 明明刚抓的却提示无效」的原因。

## 时间线（2026-12-10，同一天实测）

| 时间 | 事件 | Cookie 变化 |
|---|---|---|
| 12:20:55 | 微信授权签发 | `Authorization` 到期 **12:50:53** |
| 12:44:38 | 在公众号里打开「服务 → 座位预约」 | `wechatSESS_ID` `6f954728…` → `d376792d…`（到 13:44）、`SERVERID` 换新；**JWT 不变** |
| 12:48:43 | 用这份 Cookie 打 GraphQL `list` | 200，12 个场馆 |
| 12:51:45 | 同一份 Cookie，JWT 刚过期 | `{"errors":[{"msg":"access denied!","code":40001}],"data":{"userAuth":null}}` |

## 40001 的三种含义

| 现象 | 含义 |
|---|---|
| `{"errors":[{"msg":"access denied!","code":40001}]}` | JWT 过期或没带 `Authorization` |
| `{"errors":[{"msg":"需要登录","code":40001}]}` | 带了 JWT 但少了配套 Cookie（实测只带 `Authorization + wechatSESS_ID` 必挂） |
| 软件日志 `GraphQL 错误(code=40001): Access Denied!` | 同上，软件把平台原话打出来了 |

## 必须带哪些 Cookie

实测对比（同一个 JWT、同一时刻）：

| Cookie 集合 | 结果 |
|---|---|
| `Authorization` + `wechatSESS_ID` | 40001「需要登录」 |
| 全量（`Authorization, wechatSESS_ID, SERVERID, HMACCOUNT, Hm_*, FROM_*, v`） | 200，12 个场馆 |

所以脚本默认把 traceint 域下**所有** Cookie 都带上，并按
「`wechat.v2.traceint.com` > `.traceint.com` > 其它子域」的优先级去重。

## 换新 JWT 的正确姿势

1. 等旧 JWT 过期（脚本会告诉你到期时间）
2. 微信里重新打开一次「东北农业大学图书馆 → 服务 → 座位预约」——这次会重新走微信授权，签发新 JWT
3. 双击 `刷新抢座会话.bat`；或者反过来先双击它，加 `--wait 240` 会一直盯着，你授权完它自动接管

脚本在 JWT 已过期时**不会**把死会话推给软件（否则软件界面会变成"未登录"更迷惑），
直接返回退出码 `6` 并给出上面三步。

## 安全提醒

`Authorization` 拿到的就是完整登录态。`cookie.txt` 不要外发、不要提交到仓库
（本仓库 `.gitignore` 已排除），用完可删。

## 微信侧细节

- 微信 4.x（`Weixin.exe`）的公众号容器是 Chromium，Cookie 在
  `%APPDATA%\Tencent\xwechat\radium\web\profiles\<profile>\Network\Cookies`（SQLite）
- `multitab_*` 是公众号 H5，`webview_*` 是小程序/网页，同一站点可能只在其中一个里 —— 必须全扫
- 加密：`Local State` 里 `os_crypt.encrypted_key`（DPAPI）→ 32 字节 AES-256-GCM 主密钥；
  值前缀 `v10/v11`，`nonce=[3:15]`；新版还会在明文前塞 32 字节 host 绑定哈希，要先剥掉
- 微信开着时 `Cookies` 常常打不开（有未提交事务）→ 脚本会临时关微信读库，读完自动开回来
- `v20` 前缀是 app-bound 加密，普通权限解不了，会明确报错而不是静默失败
