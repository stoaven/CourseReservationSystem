# 部署与运维说明

## 1. 依赖

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | ≥ 3.11 | 开发用 3.14 |
| MySQL | 8.0+ | InnoDB，需要事务与行锁 |
| 微信小程序 | 基础库 3.5.5+ | 学员端与教练端同一个小程序，按角色区分 |
| Node / pnpm（仅构建机） | ≥ 22.12 / pnpm 11+ | 构建管理后台前端 `frontend-admin/`；服务器只需 nginx 托管静态文件 |

## 2. 首次部署

```bash
# 1. 建库（MySQL 8.0+，字符集 utf8mb4）
mysql -u root -e "CREATE DATABASE rowing CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"

# 2. 后端依赖
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # 或 pip install -e ".[dev]"

# 3. 配置
cp .env.example .env
# 编辑 .env：
#   DATABASE_URL=mysql+pymysql://<user>:<pass>@127.0.0.1:3306/rowing?charset=utf8mb4
#   ENCRYPTION_KEY=<BASE64 的 32 字节>
#   WECHAT_APP_ID / WECHAT_APP_SECRET=小程序凭据
# 生成加密密钥：python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"

# 4. 建表
.venv/bin/alembic upgrade head

# 5. 初始化基础数据（艇型 19 条、水域、可预约时间范围、约课策略、未来 14 天时间片）
.venv/bin/python -m app.seed

# 6. 启动（生产经 nginx 反代时加 --proxy-headers --forwarded-allow-ips 127.0.0.1）
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1

# 7. 第一个管理端账号
.venv/bin/python -m app.cli create-admin --phone 13900000000 --name 管理员

# 8. 管理后台前端：构建并同步 dist/（见第 6 节）
```

## 3. 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `DATABASE_URL` | 是 | SQLAlchemy 连接串 |
| `ENCRYPTION_KEY` | 是 | BASE64 的 32 字节。证件号与紧急联系人电话的加密密钥，**改动会导致旧数据无法解密** |
| `WECHAT_APP_ID` / `WECHAT_APP_SECRET` | 是 | 小程序凭据，用于 `wx.login` 换 openid |
| `ADMIN_COOKIE_SECURE` | 生产必填 | 管理后台登录 Cookie（`rowing_admin`）是否带 `Secure`。生产走 HTTPS 必须 `true`；本地 HTTP 调试才用 `false` |
| `DEBUG` | 否 | 默认 false |

密钥不入库、不进代码库、不进镜像；轮换需要写数据迁移。

## 4. 常驻定时任务

`APScheduler` 随 FastAPI 进程启动，内置三个任务（Asia/Shanghai）：

```
每日 02:00  重置所有会员的安全须知确认
每日 03:17  滚动生成未来 14 天的 time_slot
每日 03:43  清理 7 天前的个人消息
```

**要求：后端必须常驻单实例运行。** 任务本身幂等（重复执行不产生重复时间片），但多实例会重复触发。

部署时请确认：

- uvicorn 固定 `--workers 1`，不要再水平扩容（定时任务会跑 N 份），或改用独立调度器。
- 任务失败会写日志 `时间片生成失败`，需要接入告警。生成失败会导致会员看不到未来的可约时段。

## 5. 小程序

```bash
# 用微信开发者工具打开 miniprogram/ 目录
# 1. project.config.json 里的 appid 换成正式 AppID
# 2. 开发期勾选「不校验合法域名」；正式环境需要在 mp.weixin.qq.com 配置 request 合法域名
# 3. miniprogram/config.js 里的 prodBaseUrl 改成生产 API 地址
```

后端自检脚本（无需开发者工具）：

```bash
cd miniprogram && node scripts/check-api.js
# OK  http://127.0.0.1:8123/health -> {"code":0,"message":"ok",...}
```

## 6. 管理后台

独立的前端工程 `frontend-admin/`（React 19 + Vite + TanStack Router，SPA），构建产物挂在 `/admin/`，通过 `/api/admin/*` JSON 接口与后端通信。后端不再渲染任何页面。

| 路径 | 用途 |
|---|---|
| `/admin/login` | 登录（手机号 + 密码） |
| `/admin/` | 今日概览 |
| `/admin/boats` | 艇型库存与艇台账、标记某条艇某日不可用 |
| `/admin/members` | 会员档案、有效期、给账号设登录密码 |
| `/admin/hours` | 可预约时间范围、日期例外、生成时间片 |
| `/admin/coaches` | 教练档期与每日在场名单 |
| `/admin/announcements` | 公告发布 |
| `/admin/attendance` | 考勤报表 |

手机端可直接使用首页、艇台账、成员管理、公告四页；时间范围、教练档期、考勤报表仅桌面。

登录态是 HttpOnly Cookie（`rowing_admin`，`POST /api/admin/login` 写入、`POST /api/admin/logout` 删除），管理端账号即带管理位的会员（`role_bits` 含 4，`Member.is_admin`）。管理端接口 Cookie 优先、也接受 `Authorization: Bearer <token>`（小程序用的同一种令牌）；未登录返回 401 JSON，没有管理位或已禁用返回 403 JSON。所有 `/api/admin/*` 响应带 `Cache-Control: no-store`，写请求带 `Origin` 时必须与 `Host` 同源。

### 构建与同步前端

服务器上不需要 Node。在有 Node ≥ 22.12 与 pnpm 的机器上：

```bash
cd frontend-admin
pnpm install --frozen-lockfile
pnpm test && pnpm lint && pnpm check-types   # 可选：发版前自检
pnpm build                                   # 产物在 dist/
rsync -av --delete dist/ <服务器>:/opt/rowing/frontend-admin/dist/
```

发版顺序：同步 `dist/` → `git pull` + `alembic upgrade head` → 重启后端 → `nginx -t && systemctl reload nginx`。

### Nginx 托管 `/admin/`

```nginx
# 带哈希的 js/css 长缓存，index.html 与深层路径不缓存
location /admin/assets/ {
    alias /opt/rowing/frontend-admin/dist/assets/;
    add_header Cache-Control "public, max-age=31536000, immutable";
    try_files $uri =404;
}
location = /admin { return 301 /admin/; }       # 漏了斜杠时补上
location /admin/ {
    alias /opt/rowing/frontend-admin/dist/;
    add_header Cache-Control "no-store";
    try_files $uri $uri/ /admin/index.html;   # SPA 回退，刷新深层路径不 404
}

location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;               # 必须透传：后端校验 /api/admin 写请求的 Origin 与 Host 同源
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

后端 systemd 的 `ExecStart` 固定 `--workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1`（完整单元文件见仓库根 README）。上线后自检：

```bash
curl -I https://<你的域名>/admin/                       # 200 + Cache-Control: no-store
curl -I https://<你的域名>/admin/attendance             # 200（回退 index.html）
curl -I https://<你的域名>/admin/assets/<任一带哈希文件>  # 200 + immutable
curl -s -o /dev/null -w '%{http_code}\n' https://<你的域名>/api/admin/me   # 401，不带 Cookie
```

### 创建第一个管理员

```bash
cd backend
.venv/bin/python -m app.cli create-admin --phone 13900000000 --name 管理员
# 会提示输入密码（不回显，不要写在命令行里）
```

其它命令：

```bash
.venv/bin/python -m app.cli list-staff                    # 列出教练/运营账号
.venv/bin/python -m app.cli set-password --phone 13900000000   # 重置密码
```

也可以在后台「会员管理」页里给任意账号设密码。

## 7. 测试

```bash
cd backend
rm -f .pytest_rowing.db
.venv/bin/pytest -q          # 默认跑 SQLite，无需外部服务
.venv/bin/ruff check app tests
```

**真并发测试**只在 MySQL 下运行（SQLite 的写锁模型与 InnoDB 行锁不同）。
测试库连接串放在 `backend/.env.test`（已被 gitignore），命令里不出现连接串：

```
# backend/.env.test
TEST_DATABASE_URL=mysql+pymysql://<user>:<pass>@127.0.0.1:3306/rowing_concurrency_test?charset=utf8mb4
```

```bash
cd backend && .venv/bin/pytest -q          # 读 .env.test → 跑在 MySQL 上
cd backend && TEST_DATABASE_URL="sqlite+pysqlite:///./.pytest_rowing.db" .venv/bin/pytest -q   # 强制 SQLite
```

两个库都是**专用测试库**，可以随时重建；不要指向生产库。

### MySQL 版本

时间列用 `DATETIME(6)`（微秒精度），需要 **MySQL 5.6 以上**。

## 8. 运维备忘

### 每日必做

后台 `/admin/coaches` 设置**当日在场教练名单**。这是自由训练点名与考勤的唯一依据 —— 名单缺失则当日没人点名，出勤率随之缺失。

### 艇具维修

后台 `/admin/boats` 标记某条艇某日不可用。系统会自动把该日各时间片对应艇型的容量减一。

### 天气停训

教练或运营在教练端批量取消预约，并勾选"同时发布停训公告"：受影响的会员收到按人聚合的个人消息，所有会员在公告板看到停训通告。系统不接气象数据，取消一律由人决定。

### 备份

MySQL 常规备份即可。`ENCRYPTION_KEY` 必须与数据库分开备份 —— 丢了密钥，证件号与紧急联系人电话无法解密。

### 敏感信息

- 教练端接口在序列化阶段就不下发证件号，不是前端隐藏。
- 运营在后台查看完整证件号会写 `audit_log`（操作人、时间、目标会员）。
- 日志与异常栈不打证件号与手机号明文。

## 拼艇预约改造（add-boat-seat-booking）发版要点

- 发版时执行 `alembic upgrade head`（迁移 c80aee5bb0a1：booking 加 seat_no、
  索引重建、新表 slot_boat_state、slot_boat_usage 容量×座位数）。
  迁移向前兼容：旧版小程序提交（不带 boat_id/seat_no）会自动分配最小空座。
- 单实例约束不变；发版顺序：迁移 → 重启后端 → 小程序发版。
- 回滚：代码可回滚（旧代码读新列兼容），迁移不回滚
  （slot_boat_state 留存无害；capacity 口径差异由 refresh_usage_capacity 自愈）。
