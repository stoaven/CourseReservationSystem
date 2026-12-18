# frontend-admin

赛艇俱乐部管理后台的单页应用（React 19 + Vite + TanStack Router/Query），挂在站点的 `/admin/` 下，接口走同源 `/api/admin/*`，登录态用 HttpOnly Cookie。

## 开发

```bash
pnpm install
pnpm dev          # http://localhost:5173/admin/ ，/api 与 /media 代理到本地后端 8123
pnpm test         # Vitest（只测纯函数）
pnpm check-types  # tsc --noEmit
pnpm lint         # Biome
pnpm build        # 产物在 dist/，部署时由 nginx 作为静态站点托管
pnpm gen:api      # 后端接口有变动后重新生成 src/lib/api/schema.d.ts
```

本地开发时 Vite 代理会把请求的 `Origin` 改写成后端地址，否则后端的同源校验会拒绝写请求。

## 目录

- `src/routes/` — TanStack Router 文件路由，`_authed.tsx` 是登录后的布局（鉴权 + 应用外壳），`login.tsx` 是登录页
- `src/components/` — 应用层组件：`app-shell` / `app-sidebar` / `nav-main` / `site-header` / `page-header`；`feedback.tsx` 是写操作与读取状态的通用件：`SubmitError`（表单顶部错误条，可接 `useSubmit().errorRef` 自动滚到可见）、`SuccessNotice`、`PageSkeleton`、`LoadError`（加载失败 + 重试）、`ConfirmDialog`（破坏性操作二次确认，取消不发请求，`onConfirm` 抛错则弹窗保持打开）
- `src/components/ui/` — 基础组件（见下）
- `src/lib/` — `api/`（openapi-fetch 客户端与生成的类型）、`auth.ts`（回跳地址规则）、`session.ts`（me / 登录 / 登出）、`submit.ts`（`useSubmit`：提交不抛错、防重复点击；`useNotice`：成功提示 4 秒自动消失）、`forms.ts`（zod 常用规则：手机号、密码 8–64、必填字符串）、`nav.ts`（导航项与高亮）
- `scripts/gen-api.mjs` — 导出后端 `openapi.json` 并生成类型；后端给了默认值的字段（如成员的 `id_type`）在生成的请求体类型里仍是必填，调用时要显式传

## 基础组件的来源与同步

`src/components/ui/*`、`src/lib/utils.ts`、`src/hooks/use-mobile.ts`、`src/styles/globals.css` 拷贝自参考前端 [elmo](/Users/cheng.liu/Documents/elmo)（提交 `a27ca1a2`，2026-12-18）的 `packages/ui/src`，只在拷贝时做了三处改动：

1. `@workspace/ui/...` 的导入路径改成 `@/components/ui/...`、`@/lib/utils`、`@/hooks/use-mobile`
2. `globals.css` 去掉 `--font-geist-sans` / `--font-geist-mono` 变量，直接写 `"Geist Sans", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei"`，并补上 `button { cursor: pointer }`
3. `alert-dialog.tsx` 是用 shadcn CLI（`components.json`，style `base-vega`、baseColor zinc、lucide 图标）加的，CLI 把 `cn` 错写成依赖包 `cn`，已改回 `@/lib/utils`

`src/components/ui` 在 `biome.json` 里排除，不做格式化与 lint，保证与源文件逐字一致。

### 再同步

```bash
# 1. 拷贝源文件（以 button.tsx 为例）
cp /Users/cheng.liu/Documents/elmo/packages/ui/src/components/button.tsx src/components/ui/
# 2. 改导入路径
sed -i '' 's|@workspace/ui/components/|@/components/ui/|; s|@workspace/ui/lib/utils|@/lib/utils|; s|@workspace/ui/hooks/|@/hooks/|' src/components/ui/*.tsx
# 3. 用 md5 核对哪些文件变了，确认主题变量（globals.css 的 :root / .dark）是否也变了
# 4. 缺的组件用 CLI 加，加完检查是否误加了 "cn" 依赖、是否覆盖了已有文件
pnpm dlx shadcn@latest add <name> --overwrite
```

应用层的 `app-shell.tsx`、`app-sidebar.tsx`、`nav-main.tsx`、`site-header.tsx`、`page-header.tsx` 同样照 elmo 的 `apps/web/src/components` 改写，去掉了多租户 / 演示模式 / 命令面板部分，图标从 `@tabler/icons-react` 换成 `lucide-react`，侧边栏底部按需求改成「当前操作人：<姓名>」+「退出登录」两行。窄屏下三个仅桌面的导航项用 `hidden md:flex` 隐藏。

## 验证

纯函数用 Vitest；页面行为用无头 Chrome（DevTools 协议）在 1280px 与 390px 两个宽度各跑一遍，写操作只在本地库的临时数据上做。
