# 账号与会员 接口文档

本模块覆盖会员从「拿到微信身份 → 绑定既有档案 → 维护本人资料 → 确认安全须知 → 注销」的完整链路，以及管理后台（`frontend-admin/`，React SPA）对成员档案的登录、建档、列表（脱敏）、编辑、启用禁用与敏感信息访问审计。系统不开放自助注册：会员必须先由俱乐部线下建档，再用「手机号 + 登录密码」在小程序端完成绑定登录。

## 认证

- **令牌**：`POST /api/auth/login` 或 `POST /api/admin/login` 签发自签令牌（HMAC），有效期 30 天。载荷含 `mid`（会员 id）、`oid`（openid）、`exp`（过期时间）与 `pv`（密码版本，取自当前密码哈希）。**管理员改了某会员的密码，该会员已签发的令牌立即失效**（表现为 `40100`「登录已过期，请重新登录」）。
- **会员**：请求头 `Authorization: Bearer <token>`。账号状态不是 `active` 时返回 `40100`「会员身份不可用」。
- **教练**：`Member.is_coach`（`role_bits` 含 2）。教练端接口在 Bearer 身份之上再校验该位，不符返回 `40300`「当前账号不是教练」。
- **管理员**：`Member.is_admin`（`role_bits` 含 4，**不是** `is_coach`）。`/api/admin/*` JSON 接口先读 HttpOnly Cookie `rowing_admin`（由 `POST /api/admin/login` 设置，`SameSite=Lax`），没有 Cookie 再读 `Authorization: Bearer <token>`：
  - 未登录 / 令牌缺失、格式错、签名无效、过期、密码版本不符 → HTTP 401 JSON，`code=40100`
  - 账号被禁用，或没有管理位 → HTTP 403 JSON，`code=40300`「没有管理端权限」
  - 不再有页面重定向，所有错误都是 `{code, message, data: null}` JSON。
- **管理端接口的统一中间件**：所有 `/api/admin/*` 响应带 `Cache-Control: no-store`；写请求（非 GET/HEAD/OPTIONS）若带 `Origin`，必须与请求的 `Host` 同源，否则 `403` / `40300`「请求来源不被允许」。登录按来源 IP 限流：5 分钟内失败 10 次后返回 `429` / `42900`。
- **公开**：`POST /api/auth/login`、`POST /api/admin/login` 不需要令牌。
- `/api/admin/*` 的完整、权威清单以 OpenAPI 文档（`GET /openapi.json`）为准。本文件只展开 **登录态 + 成员** 两组；艇 / 艇型 / 时间窗口 / 时间片 / 教练档期 / 策略见 `api-scheduling.md`；以下接口尚未逐条成文：
  - `GET|POST /api/admin/announcements`，`PUT|DELETE /api/admin/announcements/{ann_id}`
  - `GET /api/admin/attendance`，`POST /api/admin/attendance/{booking_id}/checkin|absent|cancel`
  - `GET /api/admin/dashboard`

## 管理端登录

### POST /api/admin/login
**用途**：手机号 + 密码登录管理后台，成功后把令牌写进 HttpOnly Cookie `rowing_admin`（响应头 `Set-Cookie`，`Max-Age` 30 天）。只有带管理位（`is_admin`）的账号能登录；`pending_bind` 的管理员登录即视为启用（转 `active`），`disabled` / `cancelled` 不发令牌。
**权限**：公开
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| phone | body | string | 是 | 手机号，长度 6–32 |
| password | body | string | 是 | 登录密码，长度 1–64 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "member": { "id": 3, "name": "运营小刘" } }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 手机号或密码不正确，或该账号没有管理权限 |
| 40100 | 401 | 该账号已被禁用，无法登录管理后台 |
| 42900 | 429 | 登录尝试次数过多，请 5 分钟后再试 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/me
**用途**：读取当前登录管理员与其未读消息数（登录态自检）。
**权限**：管理员
**请求参数**

无请求参数。

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 3, "name": "运营小刘", "unread": 2 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

### POST /api/admin/logout
**用途**：退出管理后台。服务端不保存会话，只删除 `rowing_admin` Cookie。
**权限**：公开（不校验身份）
**请求参数**

无请求参数。

**响应示例**
```json
{ "code": 0, "message": "ok", "data": null }
```

---

## 接口

### POST /api/auth/login
**用途**：微信登录 + 档案绑定，签发访问令牌。已绑定微信的老用户只传 `code` 即可直登；首次使用需同时传手机号 + 登录密码（新会员默认 `00000000`）匹配档案并绑定微信。
**权限**：公开
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| code | body | string | 是 | `wx.login` 返回的临时授权码 |
| phone | body | string | 否 | 建档手机号；首次绑定必填，长度 ≤32 |
| password | body | string | 否 | 登录密码；首次绑定必填，长度 ≤64 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "token": "eyJtZW1iX2lkIjoyLCJvaWQiOiJv... .c2lnbmF0dXJl",
    "member": {
      "id": 12,
      "name": "张小雨",
      "nickname": "张小雨",
      "role_bits": 1,
      "is_coach": false,
      "is_admin": false,
      "status": "active",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": true,
      "ec_name": "张先生",
      "ec_relation": "父亲",
      "id_type": "id_card",
      "id_number": "110101199001011234",
      "id_number_masked": "1101********1234",
      "phone": "13800001234",
      "phone_masked": "138****1234",
      "ec_phone": "13900005678",
      "ec_phone_masked": "139****5678"
    },
    "auto": false
  }
}
```
`auto` 为 `true` 表示凭已绑定的微信 openid 直登（未提交手机号与密码）。

**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 手机号或密码不正确 |
| 40102 | 400 | 该微信尚未绑定会员，请填写手机号与登录密码完成绑定 |
| 40300 | 403 | 该账号已被禁用，请联系俱乐部 |
| 40900 | 409 | 该微信账号已绑定其他会员 |

> 登录成功后档案状态由 `pending_bind` 变为 `active`。

---

### POST /api/auth/logout
**用途**：退出登录。服务端不保存会话，客户端丢弃令牌即可。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|

无请求参数。

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "logged_out": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 令牌格式错误 / 令牌签名无效 / 登录已过期 / 会员身份不可用 |

---

### GET /api/members/me
**用途**：读取本人档案与当前身份。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|

无请求参数。

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 12,
      "name": "张小雨",
      "is_coach": false,
      "status": "active",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": true,
      "ec_name": "张先生",
      "ec_relation": "父亲",
      "id_type": "id_card",
      "id_number": "110101199001011234",
      "id_number_masked": "1101********1234",
      "phone": "13800001234",
      "phone_masked": "138****1234",
      "ec_phone": "13900005678",
      "ec_phone_masked": "139****5678"
    },
    "is_coach": false
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |

---

### POST /api/members/me/profile
**用途**：会员自助维护紧急联系人。证件号与会员资格有效期不可自助修改。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| ec_name | body | string | 是 | 紧急联系人姓名，长度 1–64 |
| ec_relation | body | string \| null | 否 | 与会员关系，长度 ≤32 |
| ec_phone | body | string | 是 | 紧急联系人手机号，长度 6–32 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 12,
      "name": "张小雨",
      "is_coach": false,
      "status": "active",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": true,
      "ec_name": "李女士",
      "ec_relation": "配偶",
      "id_type": "id_card",
      "id_number": "110101199001011234",
      "id_number_masked": "1101********1234",
      "phone": "13800001234",
      "phone_masked": "138****1234",
      "ec_phone": "13700009090",
      "ec_phone_masked": "137****9090"
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 42200 | 422 | 请求参数不合法（如字段缺失或长度越界） |

---

### POST /api/members/me/safety-confirm
**用途**：确认水上活动安全须知。未确认安全须知无法约课。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|

无请求参数。

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "safety_confirmed": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |

---

### POST /api/members/me/cancel
**用途**：注销本人账号。保留履约与考勤记录，同时脱敏并删除身份识别信息。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|

无请求参数。

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "cancelled": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |

> 注销后账号状态变为 `cancelled`，微信绑定被清空、证件号被清空、紧急联系电话被清除，后续令牌不再可用。

---

### GET /api/admin/members
**用途**：成员列表（后台成员页）。**只下发脱敏值**：没有 `phone` / `id_number` / `ec_phone` 明文字段，只有 `*_masked`；明文要点开编辑弹窗时走带审计的详情接口。支持按姓名或手机号模糊搜索。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| q | query | string | 否 | 按姓名或手机号模糊匹配；不传则返回全部 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "items": [
      {
        "id": 12,
        "name": "张小雨",
        "nickname": "张小雨",
        "gender": "female",
        "gender_text": "女",
        "avatar_url": null,
        "role_bits": 1,
        "is_coach": false,
        "is_admin": false,
        "status": "active",
        "membership_start": "2026-01-01",
        "membership_end": "2026-12-31",
        "safety_confirmed": true,
        "ec_name": "张先生",
        "ec_relation": "父亲",
        "id_type": "id_card",
        "id_number_masked": "1101********1234",
        "phone_masked": "138****1234",
        "role_tags": ["会员"],
        "id_type_text": "身份证",
        "status_text": "正常",
        "default_password": false,
        "has_emergency_contact": true,
        "ec_phone_masked": "139****5678"
      },
      {
        "id": 3,
        "name": "刘教练",
        "nickname": "刘教练",
        "role_bits": 7,
        "is_coach": true,
        "is_admin": true,
        "status": "active",
        "role_tags": ["会员", "教练", "管理"],
        "phone_masked": "139****0003",
        "default_password": false,
        "has_emergency_contact": false,
        "ec_phone_masked": ""
      }
    ]
  }
}
```
`role_tags` 由 `role_bits` 展开（1 会员 / 2 教练 / 4 管理 / 8 散客）；`default_password` 只对带教练或管理位、且仍停在默认密码 `00000000` 的账号为 `true`（保存时服务层会要求改掉）；`has_emergency_contact` 表示填了紧急联系人姓名或电话。
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

### POST /api/admin/members
**用途**：新增成员档案（建档）。新档案初始状态为 `pending_bind`，等待成员首次登录绑定。可选项留空时由服务层取默认值：昵称 = 姓名、`role_bits` = 1（会员）、有效期 = 今天起一年、密码 = 默认 `00000000`。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| name | body | string | 是 | 姓名 |
| phone | body | string | 是 | 手机号，唯一 |
| id_type | body | string | 否 | 证件类型：`id_card`（默认）/ `passport` |
| id_number | body | string | 是 | 证件号，唯一 |
| nickname | body | string \| null | 否 | 昵称，默认同姓名 |
| gender | body | string \| null | 否 | `male` / `female` / `other` |
| avatar_url | body | string \| null | 否 | 头像地址 |
| role_bits | body | int \| null | 否 | 权限位掩码 0–15（1 会员 / 2 教练 / 4 管理 / 8 散客），默认 1 |
| password | body | string \| null | 否 | 登录密码 8–64 位且不能是默认密码；**带教练/管理位时必填** |
| ec_name | body | string \| null | 否 | 紧急联系人姓名 |
| ec_relation | body | string \| null | 否 | 与会员关系 |
| ec_phone | body | string \| null | 否 | 紧急联系人手机号 |
| membership_start | body | date \| null | 否 | 资格生效日，默认今天 |
| membership_end | body | date \| null | 否 | 资格失效日，默认今天 +365 天 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 31 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 登录密码不能使用默认密码 / 登录密码长度需在 8 到 64 位之间 / 带教练或管理权限的账号必须设置登录密码 |
| 40900 | 409 | 不支持的证件类型：xxx / 证件号不能为空 / 证件号已存在 / 手机号已存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/members/{member_id}
**用途**：查看成员完整档案，**每次调用都写一条审计日志**（`action=member.view_id_number`，记录操作人与时间）。供编辑弹窗回填明文手机号 / 证件号 / 紧急联系电话，列表页不要拿它批量拉取。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 成员主键 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "nickname": "王建国",
      "gender": "male",
      "gender_text": "男",
      "avatar_url": null,
      "role_bits": 1,
      "is_coach": false,
      "is_admin": false,
      "status": "active",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": true,
      "ec_name": "王女士",
      "ec_relation": "配偶",
      "id_type": "id_card",
      "id_number": "310101198802025678",
      "id_number_masked": "3101********5678",
      "phone": "13600002222",
      "phone_masked": "136****2222",
      "ec_phone": "13600003333",
      "ec_phone_masked": "136****3333",
      "role_tags": ["会员"],
      "id_type_text": "身份证",
      "status_text": "正常",
      "default_password": false,
      "has_emergency_contact": true
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 会员不存在 |

---

### PUT /api/admin/members/{member_id}
**用途**：编辑成员属性、权限位、登录密码、紧急联系人与资格有效期。合并了旧的 `PUT .../membership`。返回与列表相同的脱敏行视图。
- **留空即不修改**：`phone` / `id_number` / `ec_phone` / `password` 传 `null` 或空串都保持原值（弹窗里明文本就不回显完整值）。
- **密码**：新密码 8–64 位且不能是默认密码；改密后该成员现有令牌全部失效。账号带教练/管理位而仍是默认密码时，必须在这个保存里一并改掉，否则 400。
- **紧急联系人**：`ec_name` / `ec_relation` 传空串即清掉对应字段；要清掉加密存储的 `ec_phone` 需显式 `clear_ec=true`（会把姓名、关系、电话一起清空）。
- **有效期**：`membership_start` 与 `membership_end` **同时传**才更新，只传一个会被忽略。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 成员主键 id |
| name | body | string \| null | 否 | 姓名 |
| phone | body | string \| null | 否 | 手机号，留空不修改；改了要唯一 |
| id_type | body | string \| null | 否 | 证件类型：`id_card` / `passport` |
| id_number | body | string \| null | 否 | 证件号，留空不修改；改了要唯一 |
| nickname | body | string \| null | 否 | 昵称，空串回落为姓名 |
| gender | body | string \| null | 否 | `male` / `female` / `other`，空串清除 |
| avatar_url | body | string \| null | 否 | 头像地址，空串清除 |
| role_bits | body | int \| null | 否 | 权限位掩码 0–15 |
| password | body | string \| null | 否 | 新登录密码，留空不修改 |
| ec_name | body | string \| null | 否 | 紧急联系人姓名 |
| ec_relation | body | string \| null | 否 | 与会员关系 |
| ec_phone | body | string \| null | 否 | 紧急联系人电话，留空不修改 |
| clear_ec | body | boolean | 否 | 显式清除整个紧急联系人，默认 `false` |
| membership_start | body | date \| null | 否 | 资格生效日（须与 `membership_end` 同时传） |
| membership_end | body | date \| null | 否 | 资格失效日（须与 `membership_start` 同时传） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "nickname": "王建国",
      "gender": "male",
      "gender_text": "男",
      "avatar_url": null,
      "role_bits": 1,
      "is_coach": false,
      "is_admin": false,
      "status": "active",
      "membership_start": "2026-03-01",
      "membership_end": "2027-02-28",
      "safety_confirmed": true,
      "ec_name": "王女士",
      "ec_relation": "配偶",
      "id_type": "id_card",
      "id_number_masked": "3101********5678",
      "phone_masked": "136****2222",
      "role_tags": ["会员"],
      "id_type_text": "身份证",
      "status_text": "正常",
      "default_password": false,
      "has_emergency_contact": true,
      "ec_phone_masked": "136****3333"
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 会员不存在 |
| 40000 | 400 | 登录密码不能使用默认密码 / 登录密码长度需在 8 到 64 位之间 / 带教练或管理权限的账号必须设置登录密码 / 有效期结束日不能早于开始日 |
| 40900 | 409 | 手机号 xxx 已被其他成员使用 / 证件号已被其他成员使用 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/members/{member_id}/status
**用途**：立即启用 / 禁用成员。禁用后无法预约课程，也无法登录小程序与管理后台。已注销（`cancelled`）的账号不受影响。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 成员主键 id |
| status | body | string | 是 | `active`（启用）或 `disabled`（禁用） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "nickname": "王建国",
      "gender": null,
      "gender_text": "",
      "avatar_url": null,
      "role_bits": 1,
      "is_coach": false,
      "is_admin": false,
      "status": "disabled",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": true,
      "ec_name": null,
      "ec_relation": null,
      "id_type": "id_card",
      "id_number_masked": "3101********5678",
      "phone_masked": "136****2222",
      "role_tags": ["会员"],
      "id_type_text": "身份证",
      "status_text": "已禁用",
      "default_password": false,
      "has_emergency_contact": false,
      "ec_phone_masked": ""
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 会员不存在 |
| 40000 | 400 | 未知的状态 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/members/{member_id}/audit
**用途**：查询该成员的敏感信息访问记录（谁在什么时候看过明文）。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 成员主键 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "items": [
      {
        "id": 5,
        "action": "member.view_id_number",
        "operator_id": 3,
        "detail": "查看完整证件号",
        "created_at": "2026-05-08T10:12:33.123456"
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 400 | 通用业务错误（`AppError` 默认码，如参数取值不对） |
| 40100 | 401 | 未登录或身份已失效 |
| 40102 | 400 | 微信尚未绑定会员，需提交手机号与密码 |
| 40300 | 403 | 没有权限执行该操作（含「没有管理端权限」「请求来源不被允许」） |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法（FastAPI 请求体校验失败） |
| 42900 | 429 | 登录尝试次数过多 |
