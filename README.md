# CourseReservationSystem

赛艇俱乐部约课系统：学员/教练微信原生小程序 + 管理后台（React SPA）+ FastAPI 后端。

## 项目结构

```
backend/         FastAPI + SQLAlchemy + MySQL 后端（小程序 API、管理端 JSON 接口 /api/admin/*、alembic 迁移）
frontend-admin/  管理后台前端（React 19 + Vite + TanStack Router，挂在 /admin/，构建产物 dist/）
miniprogram/     微信原生小程序（公告板 / 约课 / 消息 / 我的，自定义 tabBar）
openspec/        需求与任务文档
docs 后端文档 →  backend/docs/（API 说明、部署运维、小程序接入）
```

## 本地开发

```bash
# 后端（backend/ 目录，Python 3.11+，MySQL 8.0+）
mysql -u root -e "CREATE DATABASE rowing CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # 填 DATABASE_URL / ENCRYPTION_KEY / WECHAT_APP_ID / WECHAT_APP_SECRET
.venv/bin/alembic upgrade head  # 建表
.venv/bin/python -m app.seed    # 初始数据（艇型/水域/窗口/策略/时间片，仅首次）
.venv/bin/python -m app.cli create-admin --phone 13900000000 --name 管理员   # 第一个管理端账号
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8123

# 测试
.venv/bin/pytest -q
```

```bash
# 管理后台前端（frontend-admin/ 目录，Node ≥ 22.12 + pnpm）
pnpm install
pnpm dev        # http://localhost:5173/admin/ ，/api 与 /media 代理到 127.0.0.1:8123
pnpm test && pnpm lint && pnpm check-types && pnpm build
```

微信开发者工具导入 `miniprogram/` 目录；本机真机预览把 `config.js` 的 `devBaseUrl` 改成本机局域网 IP。

---

## 部署到服务器（生产）

### 前置条件（微信硬性要求）

正式环境的小程序请求域名必须是 **HTTPS + 已备案域名**。需要准备：

1. 国内云服务器（阿里云/腾讯云，2核2G 起步），Ubuntu 22.04/24.04
2. 域名解析到服务器 IP，并完成 ICP 备案
3. SSL 证书（certbot 免费签发自动续期）

### 服务器基础安装（一次性）

```bash
sudo apt update && sudo apt install -y python3-venv mysql-server nginx \
  certbot python3-certbot-nginx git
```

### 后端部署

```bash
git clone <你的仓库地址> /opt/rowing && cd /opt/rowing/backend

python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 数据库：生产用独立账号，不要用 root
sudo mysql -e "CREATE DATABASE rowing CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
  CREATE USER 'rowing'@'localhost' IDENTIFIED BY '<强密码>';
  GRANT ALL ON rowing.* TO 'rowing'@'localhost';"

# 配置（密钥不入库）
cp .env.example .env && chmod 600 .env
#   DATABASE_URL=mysql+pymysql://rowing:<密码>@127.0.0.1:3306/rowing?charset=utf8mb4
#   ENCRYPTION_KEY=$(python3 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())")
#   WECHAT_APP_ID / WECHAT_APP_SECRET=小程序凭据
#   ADMIN_COOKIE_SECURE=true   # 生产走 HTTPS，管理后台 Cookie 必须带 Secure

# 建表 + 基础数据（seed 仅首次部署跑一次，已有数据不要重复执行）
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/python -m app.cli create-admin --phone 13900000000 --name 管理员   # 第一个管理端账号

# 试跑
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/health   # {"code":0,...} 即正常
```

### 管理后台前端构建

在有 Node ≥ 22.12 与 pnpm 的机器上构建，把产物同步到服务器的 `/opt/rowing/frontend-admin/dist/`：

```bash
cd frontend-admin
pnpm install --frozen-lockfile && pnpm build   # 产物在 dist/，资源路径带 /admin/ 前缀
rsync -av --delete dist/ <服务器>:/opt/rowing/frontend-admin/dist/
```

服务器上只需要 nginx 托管这个目录，不装 Node。后端不再渲染 `/admin/*` 页面。

### 常驻运行（systemd）

`/etc/systemd/system/rowing.service`：

```ini
[Unit]
Description=Rowing booking backend
After=network.target mysql.service

[Service]
User=www-data
WorkingDirectory=/opt/rowing/backend
ExecStart=/opt/rowing/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now rowing
```

> 注意：**只跑一个后端实例**（`--workers 1`）。定时任务（03:17 滚动生成时间片、03:43 清理过期消息）随进程启动，多实例会重复执行。`--proxy-headers --forwarded-allow-ips 127.0.0.1` 让后端信任本机 nginx 传来的 `X-Forwarded-*`，日志里拿到真实客户端地址与协议。

### Nginx 反向代理 + HTTPS

```nginx
server {
    server_name <你的域名>;
    client_max_body_size 6m;            # 头像上传 ≤5MB

    # 管理后台前端（frontend-admin/dist）：带哈希的 js/css 长缓存，其余不缓存
    location /admin/assets/ {
        alias /opt/rowing/frontend-admin/dist/assets/;
        add_header Cache-Control "public, max-age=31536000, immutable";
        try_files $uri =404;
    }
    location = /admin { return 301 /admin/; }   # 漏了斜杠时补上
    location /admin/ {
        alias /opt/rowing/frontend-admin/dist/;
        add_header Cache-Control "no-store";
        try_files $uri $uri/ /admin/index.html;   # SPA：深层路径回退到 index.html
    }

    # 其余（小程序 /api、后端 /media）走后端
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

`proxy_set_header Host $host` 不能少：后端对 `/api/admin/*` 的写请求做 Origin 与 Host 同源校验，Host 不一致会被 403。

```bash
sudo certbot --nginx -d <你的域名>    # 自动配置 HTTPS 并续期
sudo nginx -t && sudo systemctl reload nginx
curl -I https://<你的域名>/admin/                 # 200，Cache-Control: no-store
curl -I https://<你的域名>/admin/attendance       # 200（回退到 index.html）
curl -I https://<你的域名>/admin/assets/index-XXXX.js   # 200，immutable
```

### 小程序端切换到生产

1. `miniprogram/config.js` 的 `prodBaseUrl` 改为 `https://<你的域名>`
2. 微信公众平台 → 开发管理 → 服务器域名：域名加入 **request 合法域名** 与 **uploadFile 合法域名**（头像上传走 uploadFile）

### 日常运维

```bash
# 更新发布（前端先在本机 pnpm build 并 rsync dist/ 到服务器，再执行下面三步）
cd /opt/rowing && git pull && cd backend \
  && .venv/bin/alembic upgrade head \
  && sudo systemctl restart rowing
sudo nginx -t && sudo systemctl reload nginx   # 改过 nginx 配置时

# 日志
journalctl -u rowing -f

# 备份（建议 crontab 每日执行）
mysqldump rowing | gzip > /var/backups/rowing-$(date +%F).sql.gz
tar czf /var/backups/rowing-media-$(date +%F).tgz /opt/rowing/backend/media
```

### 安全要点

- `.env` 含密钥，`chmod 600`，不进 git、不进日志
- `ENCRYPTION_KEY` 加密证件号/紧急联系人电话，**更换会导致旧数据无法解密**
- MySQL 只监听本机，不暴露公网

更多细节见 [backend/docs/deployment.md](backend/docs/deployment.md)。
