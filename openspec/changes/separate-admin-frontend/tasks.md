# Tasks

对应 design.md 的三段式落地：第 1–2 组是后端增量（旧后台照常可用），第 3–4 组是新增前端工程，第 5 组是一次性切换。每组做完跑一次全量测试。

## 1. 后端：登录态与管理端身份（design D5）

- [x] 1.1 新增配置项 `ADMIN_COOKIE_SECURE`（默认 false），实现 `POST /api/admin/login`（JSON 入参，沿用原登录处理：凭据校验、待绑定转正、禁用拒绝、写 Cookie）与 `GET /api/admin/me`；验证：新增 `tests/test_admin_auth.py` 用例覆盖登录成功 / 密码错误 401 / 无管理位 401 / 已禁用 401 / 待绑定转正 / Cookie 属性（本地不带 Secure、开关打开后带 Secure）全部通过
- [x] 1.2 令牌加 `pv`（密码版本）与 `ver`，`parse_token` 及各身份依赖校验 `pv`；验证：用例「改密后旧 Cookie 请求得到 401」「无 `pv` 的旧令牌得到 401」「小程序登录 + 携带令牌访问」通过，`tests/test_membership.py`、`tests/test_coach_endpoints.py` 无回归
- [x] 1.3 实现 `POST /api/admin/logout`（删 Cookie）并移除 GET 登出的接口语义（切换前旧页面的 GET 登出暂时保留到第 5 组删除）；验证：用例「登出后原 Cookie 得到 401」通过
- [x] 1.4 新增 `current_staff_api`（Cookie 优先、Bearer 兼容，校验存在 / active / 管理位）；验证：用例「不带凭据 401」「过期 401」「去掉管理位后 403」「禁用后 403」通过，且响应为 JSON 而非重定向
- [x] 1.5 登录失败限流（5 分钟 10 次 → 429）与 `/api/admin/*` 写请求的 Origin 校验；验证：用例「第 11 次失败被拒」「成功后清零」「Origin 与 Host 不一致的写请求 403」「同源 / 无 Origin 的请求放行」通过
- [x] 1.6 后端全量 `pytest -q` 与 `ruff check app tests` 通过；`backend/.env.example`（或部署文档）写明 `ADMIN_COOKIE_SECURE`

## 2. 后端：管理端 JSON 接口补齐（design D4）

- [x] 2.1 新建 `routers/admin/` 包与 `schemas/admin.py`：路由组装、统一 `no-store` 响应头、把 `admin_members.py` / `admin_scheduling.py` 并入并改用 `current_staff_api`（路径不变）；验证：`/api/admin/boat-types`、`/api/admin/policy` 等原有接口用 Cookie 调用通过，全量测试通过
- [x] 2.2 日期 / 时间 / 数字参数统一解析，格式错误返回 400；验证：考勤、档期以 `start=2026-13-40` 请求返回 400，生成时间片 `days=0` / `days=61` 返回 400，`days` 非数字返回 400
- [x] 2.3 首页接口 `GET /api/admin/dashboard`（五个统计、按时间段分组的今日明细、今日可预约时段）；验证：把 `tests/test_admin_pages.py` 里首页统计与「全取消时段」的断言迁到接口用例并通过
- [x] 2.4 艇台账接口：艇型库存、艇列表、新增 / 编辑 / 删除（不存在 404、编号重复 409）、登记不可用（日期与原因校验）、不可用列表（含当天预约数）、恢复可用；验证：`tests/test_admin_boats.py` 改为接口用例全部通过，`tests/test_admin_pages.py` 的不可用列表断言迁移通过
- [x] 2.5 成员接口：脱敏列表（带 `q` 搜索、权限标签、默认密码标记、是否有紧急联系人）、详情（明文 + 审计）、新增、编辑（留空不改 / 清空紧急联系人 / 有效期 / 默认密码规则）、启用禁用；删除 `POST /api/admin/members/reveal`；修复新增成员带 `avatar_url` 报错；验证：`tests/test_admin_pages.py` 的成员用例（列表无明文、详情写审计、新增 / 编辑 / 清空紧急联系人 / 默认密码标记）与 `tests/test_member_password_policy.py` 改为接口用例全部通过
- [x] 2.6 时间范围接口：三层读取（长期按星期几分组含启用标记、日期窗口、例外）、新增窗口（2 小时整数倍、生效日期、同开始时间冲突 409）、新增例外、删除窗口 / 例外（不存在 404）、生成时间片（返回数量）、未来七天时段（含可删除标记）、删除时间片（有「已预约」拒绝、同时清理艇额度与教练档期、不存在 404）；验证：`tests/test_club_hours_validity.py` 与 `tests/test_admin_pages.py` 的时间窗口 / 时间片用例改为接口用例全部通过
- [x] 2.7 教练档期接口：范围矩阵读取、单个时段设置（走级联取消）、全天批量；把原 `PUT /api/admin/coaches/{id}/slots` 改为同样的级联语义；验证：`tests/test_admin_coach_state.py` 改为接口用例全部通过，含「不在场取消私教课并给会员发消息」「改回可约不产生消息」
- [x] 2.8 公告接口：列表排序、发布、修改（保留发布时间与发布人）、删除；验证：`tests/test_admin_announcements.py` 改为接口用例全部通过
- [x] 2.9 考勤接口：范围 + 五个统计 + 分组明细（含签到人、`allowed_actions`）、签到 / 标缺勤 / 取消（状态不符 400，不受 60 分钟闸门限制，记录操作人）；验证：`tests/test_admin_attendance.py` 改为接口用例全部通过（原「按钮是否可用」的断言改为断言 `allowed_actions`）
- [x] 2.10 导出 OpenAPI 并检查管理端接口都有请求 / 响应模型；验证：`.venv/bin/python -c 'from app.main import app; import json; s=app.get_openapi_json(); print(sum(1 for p in s["paths"] if p.startswith("/api/admin")))'` 输出的数量与 design D4 清单一致，且 `components.schemas` 里没有匿名 `dict` 响应
- [x] 2.11 后端全量 `pytest -q` 与 `ruff check app tests` 通过；逐个确认已删除或改写的旧页面测试文件里没有丢失的业务断言（在提交说明里列出对应关系）

## 3. 前端工程脚手架（design D1、D2、D6）

- [x] 3.1 在仓库根新建 `frontend-admin/`：pnpm + Vite + React 19 + TypeScript + Biome + Vitest，`base: '/admin/'`，`server.proxy` 把 `/api`、`/media` 代理到 `127.0.0.1:8123`；`.gitignore` 排除 `node_modules/`、`dist/`；验证：`pnpm install && pnpm build && pnpm check-types && pnpm lint` 通过，`vite preview` 打开 `/admin/` 能看到占位页
- [x] 3.2 接入 TanStack Router（`basepath: '/admin'`，文件路由 `__root.tsx`、`_authed.tsx`、各页占位路由）与 TanStack Query；验证：`pnpm dev` 下直接访问 `/admin/boats`、`/admin/attendance?start=2026-12-01&end=2026-12-07`、刷新、`/admin/nope`（显示「页面不存在」）表现符合规格
- [x] 3.3 登录页 + 鉴权：`_authed` 布局 `beforeLoad` 读 `me` 查询，未登录记录当前位置并转 `/admin/login?next=`，登录成功按规则过滤 `next` 后跳转；401 清查询缓存转登录，403 显示无权限提示页；实现 `pnpm gen:api`（导出 `openapi.json` → `schema.d.ts`）与 `openapi-fetch` 客户端中间件（解包、`ApiError`、网络异常文案）；验证：Vitest 覆盖回跳地址过滤（站外、`//host`、登录页自身、合法带查询串）与中间件解包 / 401 / 网络错误；浏览器里走通「未登录 → 登录 → 回到原页」「登出 → 再操作 → 回登录页」
- [x] 3.4 从 elmo 拷贝主题、组件与应用外壳（design D2 清单），用 shadcn CLI 添加 `alert-dialog`，补中文字体回退；实现侧边导航（七项、高亮规则、操作人与退出、窄屏抽屉、三项仅桌面）与 `PageHeader`；验证：与 elmo 网页端并排截图对比按钮 / 输入框 / 表格 / 弹窗 / 侧边栏一致；390px 宽度下抽屉可开合、导航只有四项；`frontend-admin/README.md` 写明组件来源与同步方法
- [x] 3.5 通用表单与反馈件：react-hook-form + zod 封装、提交出错（保留输入、顶部错误条、滚动到可见、按钮防重复）、成功内联提示、加载骨架、读取失败重试、统一的二次确认 `AlertDialog`；验证：用一个临时演示表单在浏览器里验证 409 显示服务端 message、断网显示「网络异常…」、确认框取消不发请求

## 4. 页面（按 specs/admin-console 逐页实现）

每页的验证都包含：Vitest（纯函数）、桌面 1280px 与手机 390px 两个宽度的真实浏览器检查（只对本地库的临时数据做写操作）、`pnpm check-types` 与 `pnpm build`。

- [x] 4.1 首页：五个统计、按时间段分块的今日明细（人次 / 已取消数、按艇号座位排序）、「显示已全部取消的时段」开关、今日可预约时段、空态文案；验证：造 3 条预约（1 条取消）后数字与排序与规格一致，开关前后显示正确，390px 无横向滚动
- [x] 4.2 艇型与艇台账：库存表、不可用登记表单（默认今天、不可选过去、原因 64 字）与列表（「N 条，需另行处理」、恢复）、按艇型分组的台账与新增 / 编辑 / 删除弹窗（艇型必选）；删除走二次确认；验证：登记成功后列表新增并滚到该节，重复编号显示服务端错误，手机上点艇行弹出详情并可编辑 / 删除
- [x] 4.3 成员管理：搜索、列表（状态标签含「默认密码」及说明）、新增 / 编辑弹窗（打开时请求详情回填明文、留空不修改、清空紧急联系人、密码规则提示、默认密码警告）、启用 / 禁用（禁用前确认）；验证：列表数据里三项敏感字段只有脱敏值、打开编辑后审计记录 +1、校验失败时弹窗保留输入；手机上点成员行弹详情并可禁用
- [x] 4.4 可预约时间范围：三层说明与三节表单、窗口 / 例外删除、生成时间片（显示数量）、未来七天时段（可删除标记）；验证：`tests` 之外在浏览器里确认冲突时的 409 文案显示在对应表单顶部，底部删时间片后滚动位置不变
- [x] 4.5 教练与档期：日期范围筛选、按日分块的矩阵、点格循环切换、全天可约 / 全天不在（不在场有私教课时先确认）；验证：Vitest 覆盖状态循环；浏览器里切换一格后该格立即更新，缺勤级联确认框文案正确
- [x] 4.6 公告：发布表单、列表（范围与发布时间可读显示）、修改页 `/admin/announcements/<id>/edit`（保存 / 返回列表）、删除确认；验证：发布后列表首位是新公告，修改后发布时间不变，标题为空时的错误显示在表单内
- [x] 4.7 考勤报表：范围筛选、五个统计、按日期与时间段分组的明细、按 `allowed_actions` 显示签到 / 缺勤 / 取消（取消前确认）、签到人列、空态；验证：Vitest 覆盖可用操作映射；浏览器里把一条缺勤改判为签到后行状态与按钮随之变化
- [x] 4.8 全站复查：逐条对照 `specs/admin-console` 的场景在两个宽度各跑一遍并记录结果；`pnpm lint && pnpm check-types && pnpm test && pnpm build` 通过
  - 2026-12-19 复查记录（无头 Chrome，1280 与 390 各一遍，七个页面 + 公告修改页）：无控制台错误、无横向滚动，导航高亮正确，抽屉只列四项且项高 44。
  - 跨页场景全部通过：旧地址 `/admin/boats`、深层地址刷新保留查询串、`/admin/nope` 显示「页面不存在」、未登录转登录并回跳、401 后登录回到来源页、接口不可达显示「加载失败 + 重试」且重试恢复、断网提交显示「网络异常…」且输入保留按钮恢复、409 在表单内显示、考勤取消确认框点取消不发请求、缺勤改判签到后状态与按钮随之变化。
  - 复查中修掉：403 原先只清缓存、页面停在「加载失败 CancelledError」——改为整页跳到新增的 `/admin/forbidden`，提供「重新登录」（先清 Cookie 再去登录页，`safeNext` 拒绝把它当回跳地址）；手机端按钮 / 输入框 / 下拉统一 `min-h-11 md:min-h-0`（Button、Input、Select 基类），艇台账手机列表的状态按钮与顶栏菜单按钮补到 44×44。
  - 手机端仅剩的不足 44 的目标都在仅桌面导航的三页（时间范围的图标删除按钮 20×20、教练档期的状态格 52×32）以及复选框指示块（所在标签 44 高），按规格不要求。

## 5. 切换与收尾

- [x] 5.1 删除 `backend/app/routers/pages.py`、`backend/app/templates/base.html`、`backend/app/templates/admin/`、`admin.css`、`main.py` 里的页面异常分支、页面路由与 `/static` 挂载；验证：全量 `pytest -q` 与 `ruff check app tests` 通过，`grep -rn "templates\|pages" backend/app` 只剩文档字符串里的历史说明
- [x] 5.2 README 启动命令改为 `--workers 1` 并加 `--proxy-headers --forwarded-allow-ips 127.0.0.1`；`backend/docs/deployment.md` 增加前端构建与同步步骤、nginx `/admin/` 配置、`ADMIN_COOKIE_SECURE=true`；更新 `backend/docs/api-membership.md`、`api-scheduling.md` 的鉴权说明与接口清单；验证：按文档在本地从零走一遍（构建 → `vite preview` 或本地 nginx 检查 `/admin/`、深层路径、静态资源的状态码与缓存头）
- [x] 5.3 改写 `CLAUDE.md`：「项目概览」加 `frontend-admin/`、新增「管理后台前端」一节（常用命令、目录、组件同步、gen:api）、删除「管理后台 SSR」一节；验证：文档里的每条命令都能照着执行
- [x] 5.4 本地生产模式联调：`pnpm build` 后用 nginx（或等价静态服务）托管 `dist/`、后端单实例运行，在手机浏览器（或 390px 模拟）上完成一次「登录 → 首页 → 登记艇不可用 → 新增成员 → 退出」；验证：全程无 500、无横向滚动，接口响应均带 `Cache-Control: no-store`
  - 2026-12-19 联调记录：`pnpm build` 产物由本地 nginx 替身（同文档的缓存头与 SPA 回退规则）托管，后端以 `--workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1` 单实例另起端口；无头 Chrome 390px 走完「登录 → 首页 → 登记艇不可用 → 新增成员 → 退出」，24 个 `/api/admin` 响应全部 `no-store`、无 5xx、无控制台错误、无横向滚动，带哈希资源 `immutable`。nginx 配置本身未在本机执行（无法拉取镜像），上线前先 `nginx -t`。

## Workflow follow-up

- 发版：本地 `pnpm build` → 同步 `frontend-admin/dist/` 到服务器 → `git pull` → 重启后端 → 切换 nginx 配置；上线后用 `curl -I` 检查 `/admin/`、`/admin/attendance`、任一带哈希的静态资源。
- 发版说明里提醒：小程序用户会被登出一次并自动重新登录。
- 观察一周无回滚后归档本变更，并把 `specs/` 的三个新能力同步进主规格。
