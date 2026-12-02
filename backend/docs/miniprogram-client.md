# 小程序端说明

学员端与教练端是**同一个微信小程序**，按登录身份显示不同页面。

## 页面清单

| 路径 | Tab | 说明 |
|---|---|---|
| `pages/board/index` | 公告板 | 登录后首屏。俱乐部公告列表，置顶优先；有强提醒公告时弹覆盖层 |
| `pages/booking/index` | 约课 | 四步流程：日期与时段 → 课程类型 → （私教）选教练 → 选艇型 |
| `pages/messages/index` | 消息 | 消息中心，未读红点；预约被取消等必达消息在这里 |
| `pages/profile/index` | 我的 | 会员资料、紧急联系人维护、安全须知确认、教练工作台入口 |
| `pages/my-bookings/index` | — | 我的约课，按今天 / 即将到来 / 历史分组，可取消 |
| `pages/auth/login/index` | — | 微信登录 + 档案匹配绑定 |
| `pages/coach/daily/index` | — | 教练：每日预约列表，勾选与批量取消 |
| `pages/coach/checkin/index` | — | 教练：点名核销，按艇分组，支持现场改派 |
| `pages/coach/availability/index` | — | 教练：我的私教时段开关 |

## 目录结构

```
miniprogram/
├── app.js / app.json / app.wxss    全局与 TabBar
├── config.js                        环境配置（开发/生产 baseUrl、订阅消息模板 ID）
├── project.config.json              开发者工具项目配置
├── scripts/check-api.js             联调自检：验证后端可达且响应信封一致
└── utils/
    ├── request.js                   请求封装：带令牌、解包 {code,message,data}、401 跳登录
    └── api.js                       接口路径集中定义
```

## 关键约定

**统一响应信封**：后端返回 `{"code": 0, "message": "ok", "data": ...}`。`request.js` 负责解包；
`code != 0` 时抛出并弹 toast；HTTP 401 时清除本地令牌并跳登录页。

**令牌**：登录成功后由 `request.js` 写入 `rowing_token`，之后每个请求自动带
`Authorization: Bearer <token>`。

**不暴露艇号**：会员端任何界面与接口都不返回具体艇号。约课时由后端在事务内自动分配艇，
会员只看到艇型与余量。

**两种训练形式共用一套流程**：自由训练不指定教练；私教课在"课程类型"之后插入"选教练"一步，
选中的教练会被独占该时间片。

## 后端地址切换

`config.js` 里 `devBaseUrl` / `prodBaseUrl` 两个地址。发布版按 `envVersion === 'release'`
自动切换。

## 联调自检

不需要微信开发者工具：

```bash
cd miniprogram && node scripts/check-api.js
# OK  http://127.0.0.1:8123/health -> {"code":0,"message":"ok","data":{"status":"healthy"}}
```

## 接口契约校验

后端有一组测试解析 `utils/api.js` 里声明的路径，逐个与后端 OpenAPI 比对，
防止两侧路径漂移：

```bash
cd backend && .venv/bin/pytest -q tests/test_miniprogram_contract.py
```

## 微信开发者工具里的检查（需人工执行）

本仓库无法运行开发者工具，以下几项需在工具里确认：

1. 项目能编译预览、无报错。
2. `project.config.json` 的 `appid` 已换成正式 AppID（仓库里是 `touristappid` 游客号）。
3. 开发期勾选「不校验合法域名」；正式环境在 mp.weixin.qq.com 配置 request 合法域名。
4. 订阅消息模板 ID 已在 `config.js` 换成实际模板。
5. 真机调试：预约流程从选时段到核销走通一遍。

## 订阅消息

订阅消息只用于**提示类**（约课成功、课前提醒、约满提醒）。取消、停训、改约等必达信息一律走
消息中心，不依赖用户授权。
