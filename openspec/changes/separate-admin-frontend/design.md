# Design

动机与范围见 proposal.md，行为要求见 `specs/`。本文只讲怎么做。

## Context

- 现状：`backend/app/routers/pages.py`（`/admin/*`，31 个 POST）+ `templates/admin/*.html` + 手写 `admin.css`；视图组装写在路由里，交互写在模板内联脚本。已有一批 JSON 接口（`admin_members.py`、`admin_scheduling.py`，挂在 `/api/admin/*`），但只认 Bearer，且与页面有两处语义分叉：教练「不在场」不级联取消私教课；`GET /api/admin/members` 直接返回明文。
- 登录态是 HMAC 自签令牌（`security/auth.py`）：页面放 HttpOnly Cookie `rowing_admin`，接口走 `Authorization: Bearer`。令牌无版本信息，改密后旧令牌仍有效。
- 部署：单台服务器，nginx 把全部请求反代给一个 uvicorn（`/opt/rowing`），`/static`、`/media` 由 FastAPI 自己托管。
- 参考前端：`/Users/cheng.liu/Documents/elmo`（独立仓库）——shadcn 风格组件（`packages/ui`，style `base-vega`，Base UI + Tailwind v4，oklch 变量），外壳 `SidebarProvider` + `Sidebar variant="inset"`，Biome / Vitest / pnpm。
- 约束：后端只能单实例（定时任务随进程启动）；业务规则只住在 `services/`；数据库不做迁移；小程序不受影响。

## Goals / Non-Goals

Goals：

- 页面功能与旧后台逐条对等（以 `specs/admin-console` 的场景为验收清单），旧页面里藏在模板和内联脚本里的行为（待绑定转正、回跳地址过滤、全取消时段隐藏、删时间片的条件、考勤按钮的可用状态等）全部有归属。
- 后端新增接口只做「编排 + 序列化」，不改任何业务规则；页面测试改写为接口测试，业务断言原样保留。
- 前端工程的代码组织、工具链、组件外观与 elmo 一致，后续两边可以互相拷贝组件。

Non-Goals：

- 不做 SSR、不做深色模式切换、不做 i18n、不分页 / 导出 CSV（现有后台也没有，数据量小）。
- 不把 `frontend-admin` 并入 elmo 的 monorepo，也不发布共享组件包；样式同步靠拷贝。
- 不改小程序侧的任何接口与行为；不处理审查待办里与界面无关的条目（教练默认密码、存量脏数据等）。
- 不做服务端推送或轮询刷新；数据新鲜度靠「操作后重新拉取 + 窗口重新聚焦时拉取」。

## Decisions

### D1. 前端栈：React 19 + TanStack Router/Query + Vite，不引入 TanStack Start

- `@tanstack/react-router`（文件路由，`basepath: '/admin'`，路由文件 `src/routes/`：`__root.tsx`、`_authed.tsx` 布局、`_authed/index.tsx`、`_authed/boats.tsx` …）、`@tanstack/react-query`（数据获取与变更）、Vite、Tailwind v4、TypeScript、Biome、Vitest、pnpm。版本与 elmo 的 `pnpm-workspace.yaml` catalog 对齐。
- Vite `base: '/admin/'`，产物是纯静态文件；`index.html` 由 nginx 回退到任意 `/admin/*` 路径。
- 备选「TanStack Start 开 SPA 模式」：多出 Nitro、server functions 等运行期概念，而后台不需要 SSR / 流式渲染，弃用。备选「沿用 SSR 换个模板引擎」：解决不了交互散落在模板里的问题，弃用。
- 本地开发：`vite dev --port 5173`，`server.proxy` 把 `/api` 代理到 `http://127.0.0.1:8123`，同源所以 Cookie 直接可用；`/media`（头像）同样代理。

### D2. 样式与组件：从 elmo 拷贝，不做成依赖

- 拷贝内容：`packages/ui/src/styles/globals.css`（主题变量，保留 `.dark` 块但不做切换）、`lib/utils.ts`、`hooks/`、`components.json`，以及用到的组件源码：button、input、textarea、label、checkbox、select、dropdown-menu、dialog、table、card、badge、alert、skeleton、separator、sheet、sidebar、tooltip、form 及其依赖。应用层拷贝 `app-shell.tsx`、`page-header.tsx`、`app-sidebar.tsx`（去掉 elmo 的多租户 / 演示模式部分）、`nav-main.tsx`。
- 缺的组件用 shadcn CLI 以同一个 `components.json`（style `base-vega`、baseColor zinc）添加：`alert-dialog`（二次确认）。
- 字体：Geist Sans / Mono（`@fontsource` 自托管），`--font-sans` 追加中文回退 `"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei"`。
- 表单：react-hook-form + zod（elmo 的 `form.tsx` 同款）。zod 只做「必填、长度、密码规则」这类与后端提示一致的即时校验，服务端永远是唯一裁判；服务端返回的 message 原样显示。
- 成功反馈用内联 `Alert`（elmo 没有 toast 库，不另引）。
- 日期输入用原生 `<input type="date">` 套 Input 样式：手机上有系统日期选择器；不引入日历弹窗组件。
- 来源与同步方法写在 `frontend-admin/README.md`（拷贝自 elmo 的哪个提交、怎么再同步）。

### D3. 响应式

- 断点沿用 `md`（768px），与旧后台一致。窄屏：`Sidebar` 自动变抽屉 + 顶栏（Base UI Sidebar 自带）；三个仅桌面的导航项用 `hidden md:flex`。
- 四个手机可用页面：表格在 `md` 以下改为按行分块（同一份数据渲染两套标记，用 TailWind 的 `hidden md:block` / `md:hidden` 切换），行点击弹出 `Dialog` 做详情 / 操作。时间范围、教练档期、考勤三页在手机上允许面板内横向滚动（沿用项目宽表惯例），入口不展示。

### D4. 后端接口：`routers/admin/` 一个包，统一挂在 `/api/admin`

- 目录：`backend/app/routers/admin/`——`__init__.py`（组装，`prefix="/admin"`，统一 `dependencies`）、`deps.py`（身份依赖）、`auth.py`（login / logout / me）、`dashboard.py`、`boats.py`、`members.py`、`hours.py`、`coaches.py`、`announcements.py`、`attendance.py`、`scheduling_extra.py`（原 `admin_scheduling.py` 里保留的策略等接口）。请求 / 响应用 Pydantic 模型放在 `backend/app/schemas/admin.py`，`pages.py` 里的视图组装逻辑原样搬进对应路由函数（纯查询与整理，不写库）。
- 保留路径：与旧 JSON 接口重合的端点路径不变（`/api/admin/boat-types`、`/api/admin/boats…`、`/api/admin/club-hours…`、`/api/admin/slots…`、`/api/admin/coaches/{id}/presence`、`/api/admin/members/{id}`），新增的按资源命名（`/api/admin/dashboard`、`/api/admin/attendance`、`/api/admin/announcements` …）。
- 语义对齐：
  - `PUT /api/admin/coaches/{id}/slots` 改走 `admin_set_coach_state`（级联取消），与页面一致。
  - `GET /api/admin/members` 改为脱敏输出（`member_view` 去掉三个明文字段，另加权限标签、默认密码标记、是否有紧急联系人）；明文只走 `GET /api/admin/members/{id}`（每次调用写审计）。
  - 删除无人使用的批量明文接口 `POST /api/admin/members/reveal`。
  - 「对象不存在」统一 404、「状态 / 冲突」统一 400 / 409（旧页面里艇新增写死 400、删时间片用 400 的地方按新约定归类）。
- 错误：全部走现有 `AppError` 体系；`_parse_date` 之类的解析函数在所有带日期参数的接口上使用，格式不对返回 400 而不是 500。
- 所有响应带 `Cache-Control: no-store`（在 `admin` 子路由上用一个小依赖加响应头）。

### D5. 登录态：Cookie 为主、Bearer 兼容，令牌绑定密码版本

- 身份依赖 `current_staff_api`：先读 Cookie `rowing_admin`，没有再读 Bearer；两种来源后续校验一致（存在、`active`、带管理位）。小程序侧的 `current_member` 不变。
- 令牌增加 `pv` 字段（密码哈希 SHA-256 的前 12 位）和 `ver: 2`；校验时把 `pv` 与账号当前密码比对，不一致返回 401「登录已过期，请重新登录」；没有 `pv` 的旧令牌视为过期。副作用：上线时小程序用户会被登出一次（`utils/request.js` 的 401 处理会自动重新登录），成员在小程序改密后其它设备也会被登出——可接受。
- Cookie 属性：`HttpOnly`、`SameSite=Lax`、`Max-Age=30 天`；`Secure` 由新配置项 `ADMIN_COOKIE_SECURE` 控制（默认 `false` 便于本地 HTTP 调试，生产 `.env` 设为 `true`）。
- 登出：`POST /api/admin/logout` 删 Cookie；不再有 GET 登出。
- CSRF：`SameSite=Lax` 已挡住跨站 POST；再加一道——对 `/api/admin/*` 的非 GET 请求，若带了 `Origin` 且与请求的 `Host` 不一致则 403。
- 登录限流：进程内字典 `{来源IP: [失败时间戳…]}`，5 分钟内 10 次失败后拒绝到窗口结束，返回 429；登录成功清零。来源 IP 取 `X-Forwarded-For` 第一段，没有则取连接地址。单实例前提下够用（见 R3）。
- 回跳地址：登录接口不负责跳转；单页应用在登录页读 `?next=`，只接受以 `/admin` 开头、不带协议与主机、不是登录页自身的路径，登录成功后用路由跳转过去。未登录访问 `_authed` 布局下任一路由时，`beforeLoad` 记录当前位置并转到登录页。

### D6. 前端数据层

- `openapi-typescript` 从 FastAPI 的 `openapi.json` 生成 `src/lib/api/schema.d.ts`（提交入库）；`pnpm gen:api` 一条命令重新生成（脚本用后端 `.venv` 导出 `openapi.json` 再转类型）。
- 请求用 `openapi-fetch`，中间件统一做：解包 `{code, message, data}`、非 2xx 抛 `ApiError{status, code, message}`、网络错误转成「网络异常…」消息、401 时清空查询缓存并转登录页。
- 每个页面一组 TanStack Query hooks（`useQuery` 读、`useMutation` 写，成功后使相关查询失效）。首页与考勤页 `refetchOnFocus`，保证上课日开着页面也能看到新数据。
- 登出或 403 时 `queryClient.clear()`，避免下一位管理员看到上一位缓存里的数据。
- 时间范围的「提交后保持滚动位置」不再需要 sessionStorage：单页应用里操作不整页刷新，滚动位置天然不变；登记 / 恢复艇可用后显式 `scrollIntoView` 到「当日不可用的艇」。

### D7. 测试

- 后端：每个接口组一个测试文件；`conftest.py` 加 `admin_client` fixture（用 Cookie 登录）。原来打 `/admin/*` 页面的用例按「业务断言不变、请求改接口」逐条迁移（如 `test_admin_pages.py` 的首页统计、成员脱敏、审计，`test_admin_attendance.py` 的按钮可用状态改为断言接口返回的 `allowed_actions`）。
- 前端：Vitest 只测纯函数——回跳地址过滤、日期范围解析、考勤可用操作、状态文案映射、教练档期状态循环。类型检查（`tsc --noEmit`）与 `pnpm build` 作为每次提交的门槛。
- 真实浏览器验证：沿用项目现有的无头 Chrome（DevTools 协议）方式，对每页在桌面 1280px 与手机 390px 两个宽度各跑一遍 `specs/admin-console` 的场景，写操作只在本地库的临时数据上做。

## Risks / Trade-offs

- [功能对等有遗漏] → 规格场景逐条对应旧页面；测试迁移时每个旧用例必须在新测试里有对应或明确写明「被哪个接口场景覆盖」；最后按页在浏览器里过一遍。
- [部署时忘了开 `ADMIN_COOKIE_SECURE`] → 部署文档把 `.env` 示例与 nginx 配置一起给出；上线检查清单里单列一项。
- [限流状态在进程内，多 worker 会各算各的] → 项目本来就要求单实例；README 的 `ExecStart` 写着 `--workers 2`，与「只跑一个实例」矛盾，这次一并改成 `--workers 1`，并加上 `--proxy-headers --forwarded-allow-ips 127.0.0.1` 让来源 IP 取自 nginx。
- [`pv` 让存量令牌失效] → 上线后小程序用户自动重新登录一次，无数据影响；在发版说明里写明。
- [nginx `alias` + 回退配置容易写错导致刷新 404 或 CSS 404] → 设计文档给出完整 `location` 段，上线后用 `curl -I` 检查 `/admin/`、`/admin/attendance`、静态资源三者的状态码与缓存头。
- [明文进入前端内存] → 与旧页面相同的暴露面（仍是按次审计的接口）；列表接口脱敏，登出清缓存，不在 localStorage 存任何成员数据。
- [Geist 不含中文，字形回落系统字体] → 与 elmo 网页端表现一致；字号阶梯按 elmo 的 Tailwind 刻度。
- [构建产物需要 Node] → 默认在有 Node 的机器上构建后把 `frontend-admin/dist/` 同步到服务器（见 Migration），服务器不装 Node。

## Migration Plan

分三段提交，前两段对线上无影响，可以随做随推 `main`：

1. **后端加接口（增量）**：新建 `routers/admin/`，实现全部 `/api/admin/*` 并迁移测试；`pages.py` 与模板此时不动，旧后台照常可用。唯一的外部可见变化是令牌加 `pv`（需要发版后小程序重新登录）——这一步单独提交，发版时提示。
2. **新增 `frontend-admin/`（增量）**：脚手架、组件拷贝、七个页面、单测；构建产物不入库。本地用 `vite dev` 对着本地后端完成浏览器验证。
3. **切换（一次提交）**：删除 `pages.py`、`templates/base.html`、`templates/admin/`、`admin.css`、`main.py` 里的页面分支与 `/static` 挂载；更新 README、`backend/docs/*`、`CLAUDE.md`。发版步骤：在本地 `pnpm build` → `rsync frontend-admin/dist/ server:/opt/rowing/frontend-admin/dist/` → 服务器 `git pull && alembic upgrade head` → 改 nginx（下方）→ 重启后端。

```nginx
location /admin/ {
    alias /opt/rowing/frontend-admin/dist/;
    try_files $uri $uri/ /admin/index.html;
    location = /admin/index.html { add_header Cache-Control "no-store"; }
}
location /admin { return 301 /admin/; }
location / { proxy_pass http://127.0.0.1:8000; ... }
```

回滚：`git revert` 第 3 段的提交并撤掉 nginx 的 `/admin/` 段、重启后端，旧页面立即恢复（第 2 段的前端目录可以留着）。不在运行时保留「新旧两套后台」：两条路径都是 `/admin`，并存只能靠改前缀，徒增混淆；项目是手动发版，由你挑时间切换。

## Open Questions

- 无。
