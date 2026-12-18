# Proposal

## Why

管理后台目前是 Jinja2 服务端渲染：视图组装和表单处理都堆在 `routers/pages.py`（1392 行、31 个 POST），交互靠各模板里的内联脚本，改一处样式要在多个弹窗脚本之间手动同步，手机端适配也只能在 CSS 里打补丁。页面迭代越来越频繁，这套写法已经拖慢改动并藏了一批「只有页面上有、接口上没有」的行为差异。现在把它拆成「后端只提供 JSON 接口 + 独立的前端应用」，前后端各自可测，后续加页面不再碰 Python 模板。

## What Changes

- **BREAKING** `/admin/*` 不再由后端渲染：改为同路径下的单页应用（静态文件，由反向代理托管），URL 保持不变（`/admin`、`/admin/boats` …），手机书签不失效
- **BREAKING** 原有的 31 个页面表单接口（`POST /admin/...`）全部移除，读写一律走 `/api/admin/*` JSON 接口；业务规则不变，仍只写在 `services/` 里
- 管理端 JSON 接口补齐到覆盖全部 7 个页面（今日概览、艇台账与当日不可用、成员、可预约时间范围、教练与档期、公告、考勤），统一响应体 `{code, message, data}`，出错时沿用 400 / 401 / 403 / 404 / 409 / 429 语义，参数格式错误不再返回 500
- 现有 JSON 接口与页面对齐：教练档期设「不在场」按页面语义联动取消该教练的私教课；成员列表接口默认只返回脱敏值，明文仍走按次审计的查看接口
- **BREAKING** 删除无人使用的批量明文接口 `POST /api/admin/members/reveal`；登录令牌绑定密码版本，上线后小程序用户需重新登录一次
- 登录态沿用 HttpOnly Cookie，管理端接口改认 Cookie；同时补上登录保护：生产环境 Cookie 带 `Secure`、登出改为 POST、改密或禁用后旧登录态失效、登录失败限流
- 前端界面重写，功能与现有页面对等（含现在手机端可用的四个页面：首页、艇台账、成员、公告）；可预约时间范围、教练与档期、考勤报表仍只在桌面端提供入口
- 所有破坏性操作（删除艇 / 公告 / 窗口 / 时间片、考勤取消、教练不在场的级联取消、禁用成员、恢复艇可用以外的写操作）在界面上一律二次确认，并说明后果
- 删除 `routers/pages.py`、`templates/admin/`、`templates/admin.css` 与对应页面测试；页面测试改写为接口测试，业务断言保留

## Capabilities

### New Capabilities

- `admin-auth`: 管理员登录、登出与会话——凭据校验、登录态 Cookie 的签发与失效、未登录 / 无权限时管理端接口的响应、登录回跳地址的限制、登录失败限流
- `admin-api`: 管理端 JSON 接口——覆盖后台全部页面的数据读取与写操作，与原服务端渲染页面在业务语义上对等（含教练档期级联、敏感字段脱敏与按次审计、时间片删除条件），统一错误响应
- `admin-console`: 后台单页应用——路由与导航、桌面 / 手机两套布局、各页面的展示与操作、表单出错时的反馈、破坏性操作的二次确认

### Modified Capabilities

（无。预约、排期、考勤、消息等业务规则不变，对应能力的规格不动。）

## Impact

- 后端：新增 `routers/admin_api/`（把 `admin_members.py`、`admin_scheduling.py` 并入并补齐缺口），`security/auth.py` 增加管理端接口用的身份依赖与登录限流，`main.py` 的鉴权异常处理改为只服务 `/api`；删除 `routers/pages.py`、`templates/base.html`、`templates/admin/`、`admin.css`
- 测试：`test_admin_pages.py`、`test_admin_auth.py`、`test_admin_boats.py`、`test_admin_attendance.py`、`test_admin_coach_state.py`、`test_admin_announcements.py`、`test_club_hours_validity.py`、`test_member_password_policy.py` 中走页面的用例改为走接口
- 新增前端工程 `frontend-admin/`（仓库根，与 `backend/`、`miniprogram/` 平级），技术栈与界面风格对齐 `/Users/cheng.liu/Documents/elmo` 的前端：React 19、TanStack Router / Query、Vite、Tailwind CSS v4、Base UI 之上的 shadcn 风格组件；构建产物为静态文件
- 部署：nginx 增加 `/admin/` 静态目录（`index.html` 不缓存、带哈希的资源长缓存），`/api/` 仍反代到 FastAPI；服务器不需要 Node 进程。README 与 `backend/docs/deployment.md`、`api-membership.md`、`api-scheduling.md` 同步更新
- 文档：`CLAUDE.md` 的「管理后台 SSR」一节改写为前端工程说明
- 小程序不受影响；数据库无迁移
- 顺带关闭 2026-12-11 后台审查待办的第 3 项（登录保护）、第 7 项（删时间片 500）、第 9 项（破坏性操作无确认）、第 11 项（手改日期参数 500）
