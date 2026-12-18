# Spec Delta

## Purpose

管理员进入管理后台的身份机制：手机号 + 密码登录、登录态 Cookie 的签发与失效、管理端接口对未登录和无权限请求的响应，以及登录回跳与失败限流。

## ADDED Requirements

### Requirement: 管理员登录
管理端登录接口 SHALL 接受手机号和密码，仅当账号存在、带「管理」权限位且密码正确时签发登录态；任一条件不满足时返回 401，且不区分是哪一项不对。

#### Scenario: 密码错误
- **WHEN** 用已存在的管理账号手机号提交错误密码
- **THEN** 返回 401，提示「手机号或密码不正确，或该账号没有管理权限」，不签发登录态

#### Scenario: 账号没有管理权限
- **WHEN** 用只带会员或教练权限位的账号的正确密码登录
- **THEN** 返回 401，提示与密码错误时相同

#### Scenario: 登录成功
- **WHEN** 用状态正常的管理账号提交正确密码
- **THEN** 返回 2xx，响应带上登录态 Cookie，响应体给出该管理员的 ID 和姓名，不含令牌本身

### Requirement: 待绑定账号登录时转正
状态为「待绑定」的管理账号登录成功时，系统 SHALL 把状态改为「正常」并照常签发登录态；已禁用或已注销的账号不得登录。

#### Scenario: 待绑定账号首次登录
- **WHEN** 状态为「待绑定」的管理账号用正确密码登录
- **THEN** 登录成功，该账号状态变为「正常」

#### Scenario: 已禁用账号
- **WHEN** 状态为「已禁用」的管理账号用正确密码登录
- **THEN** 返回 401，提示「该账号已被禁用，无法登录管理后台」，不签发登录态

### Requirement: 登录态 Cookie 属性
登录态 SHALL 只通过 Set-Cookie 下发：HttpOnly、SameSite=Lax、有效期 30 天；经 HTTPS 对外提供服务时 MUST 带 Secure。登录接口之外的任何响应不得下发令牌。

#### Scenario: 生产环境登录
- **WHEN** 在启用 HTTPS 的部署上登录成功
- **THEN** Set-Cookie 包含 HttpOnly、Secure、SameSite=Lax，Max-Age 为 30 天

#### Scenario: 本地 HTTP 调试
- **WHEN** 在未启用 HTTPS 的本地环境登录成功
- **THEN** Set-Cookie 包含 HttpOnly、SameSite=Lax，不带 Secure

### Requirement: 登录回跳地址限制
登录成功后的跳转地址 SHALL 只接受本站 `/admin` 下的路径（可带查询串），拒绝登录 / 登出地址自身、带协议或主机名的地址以及其它路径；不合法时回到后台首页。

#### Scenario: 从登录页回到来源页
- **WHEN** 未登录打开 `/admin/attendance?start=2026-12-01&end=2026-12-07` 被送到登录页并登录成功
- **THEN** 浏览器落到 `/admin/attendance?start=2026-12-01&end=2026-12-07`

#### Scenario: 回跳地址指向站外
- **WHEN** 登录请求带的回跳地址是 `https://evil.example/admin` 或 `//evil.example/admin`
- **THEN** 登录成功后落到 `/admin`

#### Scenario: 回跳地址是登出地址
- **WHEN** 登录请求带的回跳地址是 `/admin/logout`
- **THEN** 登录成功后落到 `/admin`

### Requirement: 管理端接口对未登录请求的响应
管理端接口对未带登录态或登录态无效 / 过期的请求 SHALL 返回 401 的 JSON 错误响应（提示「请先登录管理后台」或「登录已过期，请重新登录」），不得返回页面或重定向。

#### Scenario: 未登录调用接口
- **WHEN** 不带 Cookie 请求任一管理端接口
- **THEN** 返回 401，响应体为 `{code, message, data}`，message 为「请先登录管理后台」

#### Scenario: 登录态过期
- **WHEN** 带已过期的登录态 Cookie 请求管理端接口
- **THEN** 返回 401，message 为「登录已过期，请重新登录」

### Requirement: 管理端接口对无权限请求的响应
登录态有效但账号已禁用、已注销或不再带「管理」权限位时，管理端接口 SHALL 返回 403 的 JSON 错误响应，提示「没有管理端权限」。

#### Scenario: 管理权限被取消后继续操作
- **WHEN** 某管理员的管理权限位被去掉后，用其原有登录态请求管理端接口
- **THEN** 返回 403，message 为「没有管理端权限」

#### Scenario: 账号被禁用后继续操作
- **WHEN** 某管理员被禁用后，用其原有登录态请求管理端接口
- **THEN** 返回 403，message 为「没有管理端权限」

### Requirement: 登出
登出 SHALL 只接受 POST 请求，成功后清除登录态 Cookie；GET 请求登出地址不得产生登出效果。

#### Scenario: 主动登出
- **WHEN** 已登录管理员提交登出请求
- **THEN** 响应清除登录态 Cookie，其后带原 Cookie 请求管理端接口得到 401

#### Scenario: 用 GET 请求登出地址
- **WHEN** 以 GET 请求登出地址
- **THEN** 返回 405，登录态保持有效

### Requirement: 改密后旧登录态失效
管理员的登录密码被修改后，该账号此前签发的所有登录态 SHALL 立即失效（本次修改后重新登录的除外）。

#### Scenario: 改密后继续使用旧登录态
- **WHEN** 管理员 A 的密码在成员管理里被修改，随后有人用 A 修改前的登录态 Cookie 请求管理端接口
- **THEN** 返回 401，message 为「登录已过期，请重新登录」

### Requirement: 登录失败限流
同一来源在短时间内连续登录失败达到上限后，系统 SHALL 在一段时间内拒绝该来源的登录尝试（含正确密码），返回 429 并提示稍后再试；登录成功后重新计数。

#### Scenario: 连续猜密码
- **WHEN** 同一来源 5 分钟内连续 10 次登录失败后第 11 次提交，即使密码正确
- **THEN** 返回 429，message 为「登录尝试次数过多，请 5 分钟后再试」，不签发登录态

#### Scenario: 限流期结束后登录
- **WHEN** 上一步的来源等待限流窗口结束后再用正确密码登录
- **THEN** 登录成功
