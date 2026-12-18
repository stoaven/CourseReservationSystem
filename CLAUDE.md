# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概览

赛艇俱乐部约课系统，四个组成部分：

- `backend/` — FastAPI + SQLAlchemy 2.x + MySQL，提供小程序 API 与管理端 JSON 接口（`/api/admin/*`），不渲染页面
- `frontend-admin/` — 管理后台 SPA（React 19 + Vite + TanStack Router/Query），挂在站点 `/admin/`，构建产物由 nginx 托管
- `miniprogram/` — 微信原生小程序（公告板/约课/消息/我的 + 教练端），无构建步骤，用微信开发者工具打开
- `openspec/` — 需求规格（specs/）与变更提案（changes/），业务规则的权威来源

## 常用命令

所有后端命令在 `backend/` 目录下执行：

```bash
.venv/bin/pytest -q                      # 全量测试（默认 SQLite 文件库；设 TEST_DATABASE_URL 走 MySQL）
.venv/bin/pytest -q tests/test_booking.py            # 单文件
.venv/bin/pytest tests/test_booking.py::test_name    # 单用例
.venv/bin/ruff check app tests           # lint（IDE 的 pylint 噪音可忽略，以项目 ruff 为准）
.venv/bin/alembic upgrade head           # 建表/迁移
.venv/bin/python -m app.seed             # 初始数据（仅首次；艇型/窗口/策略/时间片）
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8123   # 本地运行
.venv/bin/python -m app.cli --help       # create-admin / set-password / list-staff
```

管理后台前端的命令在 `frontend-admin/` 目录下执行（Node ≥ 22.12 + pnpm）：

```bash
pnpm dev          # http://localhost:5173/admin/ ，/api 与 /media 代理到 127.0.0.1:8123
pnpm test         # Vitest，只测纯函数
pnpm check-types  # tsc --noEmit
pnpm lint         # Biome
pnpm build        # 产物 dist/，发版时 rsync 到服务器
pnpm gen:api      # 后端 /api/admin 接口有变动后重新生成 src/lib/api/schema.d.ts
```

改模型后生成迁移：`.venv/bin/alembic revision --autogenerate -m "..."`，生成后**必须人工检查**并 `alembic upgrade head && alembic check` 验证零漂移。本项目已知坑：时间列须 DATETIME(6) 微秒精度（普通 DATETIME 会四舍五入）；autogenerate 会丢 server_default（如 CURRENT_TIMESTAMP(6)，需手写补回）；改 NOT NULL 时注意别清掉列的 DEFAULT。

环境配置在 `backend/.env`（不入库）：`DATABASE_URL`、`ENCRYPTION_KEY`（AES-GCM 加密证件号，换 key 旧数据不可解密）、`WECHAT_APP_ID/SECRET`、`ADMIN_COOKIE_SECURE`（生产 HTTPS 设 true）。

小程序改动用微信开发者工具重新编译即可；无 lint。JS 语法可用 `node --check <file>` 快速验证。

## 后端架构

分层固定：`routers/`（参数校验+编排，不放业务规则）→ `services/`（业务规则，唯一写业务数据的地方）→ `models/`。改业务行为先找 service。

### 请求与错误

- 所有 API 挂在 `/api` 前缀下（`routers/__init__.py` 组装）。小程序接口用 Bearer token（`security/auth.py` 的 `issue_token/current_member`）；管理端接口在 `routers/admin/` 包（`/api/admin/*`，`schemas/admin.py` 放请求/响应模型），身份统一用 `deps.current_staff_api`（HttpOnly Cookie `rowing_admin` 优先、Bearer 兼容；未登录 401、无管理位或禁用 403，都是 JSON），日期/数字参数用 `deps.parse_date` / `parse_int_range`（格式错返回 400）。`middleware.AdminApiMiddleware` 给 `/api/admin/*` 响应加 `Cache-Control: no-store`，并对带 `Origin` 的写请求做同源校验。后端不渲染任何页面，`/admin/*` 由 nginx 指向 `frontend-admin/dist/`。
- 统一响应体 `{code, message, data}`，`code != 0` 即失败。业务错误抛 `app/errors.py` 的异常类（NotFound/Conflict/Unauthorized/Forbidden），全局 handler 转 JSON。新增业务校验优先抛 `Conflict`。

### 核心领域规则（改代码前必读）

- **防超卖**：预约占用走 `UPDATE slot_boat_usage SET used=used+1 WHERE used < capacity` 条件更新 + 插入用 `SAVEPOINT (begin_nested)` 包住，靠唯一索引 `uq_booking_slot_user`（一人一时段一条）与 `uq_booking_slot_boat` 兜底。改并发相关代码必须真 MySQL 并发压测（SQLite 语义一致但弱）。
- **取消**：`booking_service.cancel_booking` 置 `boat_id=None`（唯一索引允许多 NULL）、原艇号存 `cancelled_boat_id`、按 `boat_type_id` 释放额度、给会员发消息。任何新的取消入口必须走这个函数。
- **权限位**：`member.role_bits` 位掩码——1=会员、2=教练、4=管理、8=散客。`is_coach/is_admin` 是 property（不是列）。行锁查询用 `role_bits.bitwise_and(N)`。
- **约课策略**：`BookingPolicy.scope`（"free"/"private"）各一条，含提前时长/取消截止/展望天数。改派/取消是否受限由调用方身份决定（会员受限，教练/运营不受限）。
- **时间窗口三层优先级**（`scheduling.windows_for_date`）：日期例外(closed/extra) > 日期设置（带 valid_from/to 的临时周规则）> 星期几设置（长期）。重叠时高优先级覆盖，低优先级只保留"能整切成 2 小时片"的剩余段。**生成时间片只增不删**——改窗口后旧时间片仍在库里，需要按当前配置清理无人预约的时间片。**同一（星期几, 开始时间）只存一行**（唯一索引 `uq_club_hours_window`，长期还是临时由有没有生效日期决定）：`set_club_hours` 遇到已有行时，生效日期相同才算修改结束时间，不同就报 `Conflict`——长期窗口和临时窗口不能互相覆盖，要让两者并存，开始时间必须不同。
- **签到闸门**：教练点名在课次开始前 60 分钟才开放（`coach.py checkin`）；后台代签到不受限。后台还能标「缺勤」：已预约 / 已到 / 缺勤三者可以互相改判（点错能改），已取消、被教练调整过的不能点名；状态流转统一走 `booking_service.record_attendance`，它同时记下操作人和时间。
- **艇当日不可用**：登记 / 恢复后要调 `scheduling.refresh_day_capacity` 重算当天各时间片的艇型容量。已约在这条艇上的预约不会自动取消（后台列表会标出「N 条，需另行处理」）；后台只允许登记今天及以后的日期（列表也只列这些）。
- **个人消息保留 7 天**：每日 03:43 定时清理（`scheduler.py`）；03:17 滚动生成未来 7 天时间片。定时任务随进程启动，**后端只能单实例**。

### 敏感数据

证件号/紧急联系人电话 AES-GCM 加密存储（`security/crypto.py`），精确匹配靠 HMAC 盲索引 `id_number_hash`。查看完整值必须走带审计的接口（`audit_log`）。不要在日志/响应里带明文。

- **后台成员列表只下发脱敏值**：`GET /api/admin/members` 不带完整手机号/证件号/紧急联系电话。前端打开「编辑」弹窗时才调 `GET /api/admin/members/{id}`（每次调用写审计）拉明文回填，密码留空提交即「不修改」。给前端加敏感字段必须走这条路，不要把明文塞进列表接口。
- **登录密码**：普通会员默认 `00000000`（小程序首次绑定微信时用手机号 + 密码匹配档案）；带教练/管理位（`members.STAFF_ROLE_BITS`）的账号不得停在默认密码上——新建必须设置密码，编辑时若仍是默认密码也要在这次保存里一并改掉（服务层 `members._password_hash_for`，8–64 位且不能是默认密码）。后台在成员的「编辑」弹窗里设置密码，列表会标出「默认密码」。令牌带密码版本，改密后旧令牌立即失效。

## 小程序架构

- 页面在 `pages/`，TabBar 是自定义组件 `custom-tab-bar/`（z-index 99；各 tab 页 `onShow` 需 `getTabBar().setData({selected})`）。
- 网络请求只经 `utils/request.js`（自动带 token、统一 `{code,message,data}` 解包、401 清 token 跳登录）。`post/get` 第三参可选：`silent: true` 关闭全局错误 toast（页面自己用弹窗展示错误时用）。
- 接口方法集中在 `utils/api.js`，页面不得直接 `wx.request`。新页面要在 `app.json` 注册。
- **弹窗家族**：预约确认/失败、签到失败、自动登录欢迎等弹窗共用同一套自绘样式（`err-mask/err-card/err-title/err-msg/err-btn`，卡片 620rpx），样式在每个页面的 wxss 里各自有一份同名定义（微信页面样式不共享）——改样式要注意多页同步。遮罩位置用 padding 不对称控制（哪边留白多弹窗偏反方向）；遮罩定位必须用显式 `top/left/right/bottom`，**不要用 `inset`**（真机 WebView 不支持）。
- 教练端页面（coach/*）按角色进入；后台/小程序的角色数据源都是 `role_bits`。

## 小程序字号阶梯与对照表

**字号阶梯**：文字只用这 7 档（rpx），不要取阶梯外的值；文字不小于 24（12px）。

| 档位 | 用于 |
|---|---|
| 24 | 徽章、状态胶囊、步骤名、辅助说明、计数、弱化文字（`.muted`） |
| 26 | 字段标签、日期/时间胶囊、卡片说明行（`.bk-meta`）、次级文字 |
| 28 | 正文、详情行里只读的值 |
| 30 | 按钮、课次时间、输入框/选择框里的值 |
| 32 | 卡片标题、弹窗标题 |
| 36 | 页面级标题（昵称） |
| 40 | 弹窗里的大日期 |

例外（不在阶梯上）：自定义导航标题 17px（与微信原生导航一致）；头像、箭头、对勾、拖拽手柄等图标字符。多行正文的行高统一 1.7。

**文字颜色**：正文 `#1f2d3d`、次级 `#5a6b7d`、弱化文字 `#646f7b`（在白底、页面底、灰色胶囊底上均 ≥ 4.5:1；不要再用更浅的灰做文字）。禁用态 `#9aa7b0`、不可操作的整行 `#9aa7b2` 不在此列。

全局基准（app.wxss）：`page` 28 / `.card-title` 32 / `.primary-btn` 30 / `.ghost-btn` 28 / `.muted` 24 / `.tag` 24 / `.empty` 26 / tabBar `.tab-item` 30（rpx，下同）。

**通用弹窗家族（err-*，各页有独立同名定义）**：`.err-title` 32、`.err-msg` 30、`.err-btn` 30，各页统一。

**状态徽章与胶囊**：`.status-pill/.status-badge` 24、`.date-chip` 26（profile 的 `.day-chip`、checkin 的 `.time-chip` 同为 26）、`.pin-chip` 24、`.tag`（含 tag-warn）24、课表格子里的 `.cal-pill` 24。

**主要页面速查**：

| 页面 | 关键类 → 字号 |
|---|---|
| board 公告板 | `.ann-title` 32 / `.alert-title` 32 / `.ann-body`、`.alert-body`、`.safety-body` 28 / `.pin-chip` 24 / `.ann-foot` 24 |
| booking 预约 | `.hero-date` 40 / `.confirm-title` 32 / `.type-label` 30 / `.hero-time` 28 / `.confirm-value` 28 / `.confirm-label` 26 / `.label` 26 / `.step-label` 24 / `.confirm-tip` 24 |
| my-bookings 我的预约 | `.group-title` 32 / `.bk-time` 30 / `.date-chip` 26 / `.bk-meta` 26 / `.mate-label` 26 / `.mate-value` 28 / `.status-pill` 24 / `.group-count` 24 / `.cfm-btn` 30 |
| messages 消息 | `.msg-title` 30 / `.msg-body` 28 / `.link` 26 / `.swipe-btn` 26 |
| schedule 课表 | `.cal-month` 32 / `.cal-day` 28 / `.dlg-time-start` 28 / `.dlg-boat-type` 26 / `.cal-pill`、`.cal-week-cell`、`.cal-legend-item`、`.dlg-half` 24 |
| profile 我的 | `.nickname` 36 / `.drawer-row` 30 / `.t-start` 30 / `.session-main` 28 / `.info-value` 28 / `.info-label` 26 / `.day-chip` 26 / `.head-id`、`.session-sub`、`.t-end`、`.status-badge` 24 |
| profile/edit 编辑资料 | `.section` 30 / `.input` 30 / `.save-btn` 30 / `.label` 26 / `.avatar-chip` 24 |
| auth/login 登录 | `.input` 30 / `.err-title` 32 / `.label` 26 / `.form-grid`（表单）30 / 26 |
| coach/checkin 点名 | `.err-title` 32 / `.field-value` 30 / `.who` 28 / `.time-chip` 26 / `.field-label` 26 / `.bk-meta` 26 / `.dot`（到/缺胶囊）、`.small` 24 |
| coach/bookings 私教预约 | `.group-title` 32 / `.bk-time` 30 / `.date-chip` 26 / `.bk-meta` 26 / `.mate-label` 26 / `.mate-value` 28 / `.status-pill` 24 |
| coach/availability 可约时段 | `.time` 28 / `.state` 24 |
| coach/daily 每日预约 | `.bk-date` 28 / `.bk-line` 26 / `.status` 24（该页目前没有入口） |

改字号前先 `grep "font-size" <页面>.wxss` 确认同名类是否有重复定义（后者覆盖前者）。页面样式里只留模板实际用到的类；排查没用到的规则时注意：由数据绑定加上的修饰类（如 `class="status-pill {{b.status}}"` 里的 `attended`）在本页源码里搜不到字面量，但它在用。

## 管理后台前端（frontend-admin/）

React 19 + Vite（`base: '/admin/'`）+ TanStack Router/Query + react-hook-form/zod + Tailwind v4 + shadcn/Base UI；Biome 做 lint，Vitest 只测纯函数。目录与组件来源详见 `frontend-admin/README.md`。

- **路由**：文件路由在 `src/routes/`，`routeTree.gen.ts` 由插件自动生成，不要手改。`_authed.tsx` 是登录后布局（`beforeLoad` 读 `me` 查询，未登录转 `/admin/login?next=`），`login.tsx`、`forbidden.tsx` 在布局外。新增页面 = 加路由文件 + `src/lib/nav.ts` 加导航项。
- **接口**：`import { api } from "@/lib/api"`（openapi-fetch，类型来自生成的 `schema.d.ts`），每个领域在 `src/lib/api/<领域>.ts` 放 `queryOptions`；后端 `/api/admin` 一变就 `pnpm gen:api`。路径必须是字面量——`/api/admin/attendance/{id}/{action}` 这种动态段不能拼变量，要分别调用每个具体路径。中间件统一解包 `{code,message,data}`：`code != 0` 抛 `ApiError`（带服务端 message），401 清查询缓存转登录页，403 整页转 `/admin/forbidden`，网络异常抛带「网络异常…」文案的错误。
- **写操作套路**：zod 校验 → `useSubmit`（不抛错、防重复点击、出错时 `SubmitError` 滚到可见并保留输入）→ 成功 `useNotice` 内联提示 4 秒 + `invalidateQueries`。破坏性操作用 `ConfirmDialog` 二次确认（取消不发请求）。通用件都在 `src/components/feedback.tsx`。
- **手机端**：首页、艇台账、成员管理、公告四页在 390px 下必须可用（无横向滚动、可点目标 ≥ 44×44）；时间范围、教练档期、考勤报表仅桌面。`Button/Input/Select` 基类已带 `min-h-11 md:min-h-0`，表格用 `hidden md:table` + `md:hidden` 行块列表两套渲染。样式只用现有主题变量，不加新色值。
- **基础组件** `src/components/ui/*` 拷贝自 elmo（`biome.json` 已排除，保持与源文件逐字一致），同步方法见 README「再同步」。
- **验证**：Vitest 测纯函数（`src/lib/*.test.ts`）；页面行为用无头 Chrome 在 1280px 与 390px 各走一遍，写操作只对本地库的临时数据做。

## 测试约定

- `tests/factories.py` 提供造数工具（艇池/会员/时段/额度）；`conftest.py` 每用例清表。
- 客户端 fixture 与测试共用同一 session（无 REPEATABLE READ 快照问题）；对真实 MySQL 验证并发时另开会话并注意快照隔离。
- 微信 `code2session` 可用 `set_code2session_override` 替身（见 test_membership.py）。
- 时间敏感逻辑（签到闸门、消息保留期）的测试通过移动 `TimeSlot.date` / 直接设置 `created_at` 制造条件，不要 mock 时钟。

## 部署

见 README.md「部署到服务器」与 `backend/docs/deployment.md`。关键点：单实例、`alembic upgrade head` 在发版时执行、`media/` 与 `.env` 不入 git；管理后台前端在本机 `pnpm build` 后把 `frontend-admin/dist/` 同步到服务器，nginx 把 `/admin/` 指向它（其余路径反代后端）。

## 提交习惯

功能完成即 commit（中文标题 + 要点列表），随做随推 GitHub（origin/main）。管理员密码用 CLI 重置（`python -m app.cli set-password --phone <手机号>`），不在任何文件里明文保存。
