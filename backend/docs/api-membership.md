# 账号与会员 接口文档

本模块覆盖会员从「拿到微信身份 → 绑定既有档案 → 维护本人资料 → 确认安全须知 → 注销」的完整链路，以及运营侧对会员档案的建档、查询、资格有效期维护与敏感信息访问审计。系统不开放自助注册：会员必须先由俱乐部线下建档，再用「手机号 + 姓名或证件号后四位」在小程序端完成绑定登录。

## 认证

- **会员**：`POST /api/auth/login` 成功后拿到令牌，后续请求带请求头 `Authorization: Bearer <token>`。令牌有效期 30 天，过期需重新登录。
- **运营**：`Member.is_coach == true` 的账号（教练同时具备运营权限）。管理端接口统一要求该身份。
- **公开**：无。`POST /api/auth/login` 本身不需要令牌。
- 令牌无效、缺失或账号已注销时返回 `40100`；非运营身份访问管理端接口返回 `40100`（提示「没有管理端权限」）。

## 接口

### POST /api/auth/login
**用途**：微信登录 + 档案匹配绑定，签发访问令牌。
**权限**：公开
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| code | body | string | 是 | `wx.login` 返回的临时授权码 |
| phone | body | string | 是 | 建档手机号，长度 6–32 |
| name_or_id_tail | body | string | 是 | 姓名，或证件号后四位（用于二次核对身份） |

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
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40400 | 404 | 没有找到对应的会员档案，请联系俱乐部办理 |
| 40400 | 404 | 身份信息与档案不匹配，请联系俱乐部核对 |
| 40900 | 409 | 该微信账号已绑定其他会员 |

> 登录成功后档案状态由 `pending_bind` 变为 `active`。

---

### POST /api/auth/logout
**用途**：退出登录。服务端不保存会话，客户端丢弃令牌即可。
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
|---|---|---|---|---|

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
**用途**：会员档案列表，支持按姓名或手机号模糊搜索。
**权限**：运营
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
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |

---

### POST /api/admin/members
**用途**：新增会员档案（建档）。新档案初始状态为 `pending_bind`，等待会员首次登录绑定。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| name | body | string | 是 | 姓名，长度 1–64 |
| id_type | body | string | 是 | 证件类型：`id_card` / `passport` |
| id_number | body | string | 是 | 证件号，长度 4–64，唯一 |
| phone | body | string | 是 | 手机号，长度 6–32，唯一 |
| ec_name | body | string \| null | 否 | 紧急联系人姓名 |
| ec_relation | body | string \| null | 否 | 与会员关系 |
| ec_phone | body | string \| null | 否 | 紧急联系人手机号 |
| membership_start | body | date \| null | 否 | 资格生效日，默认今天 |
| membership_end | body | date \| null | 否 | 资格失效日，默认今天 +365 天 |
| is_coach | body | boolean | 否 | 是否具备教练/运营身份，默认 `false` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "is_coach": false,
      "status": "pending_bind",
      "membership_start": "2026-01-01",
      "membership_end": "2026-12-31",
      "safety_confirmed": false,
      "ec_name": "王女士",
      "ec_relation": "配偶",
      "id_type": "id_card",
      "id_number": "310101198802025678",
      "id_number_masked": "3101********5678",
      "phone": "13600002222",
      "phone_masked": "136****2222",
      "ec_phone": "13600003333",
      "ec_phone_masked": "136****3333"
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40900 | 409 | 不支持的证件类型：xxx |
| 40900 | 409 | 证件号不能为空 |
| 40900 | 409 | 证件号已存在 |
| 40900 | 409 | 手机号已存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/members/{member_id}
**用途**：查看会员完整档案（含明文证件号与手机号）。该操作会写入敏感信息访问审计日志。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 会员主键 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "is_coach": false,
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
      "ec_phone_masked": "136****3333"
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 会员不存在 |

---

### PUT /api/admin/members/{member_id}/membership
**用途**：设置会员资格有效期。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 会员主键 id |
| membership_start | body | date | 是 | 资格生效日 |
| membership_end | body | date | 是 | 资格失效日 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "member": {
      "id": 31,
      "name": "王建国",
      "is_coach": false,
      "status": "active",
      "membership_start": "2026-03-01",
      "membership_end": "2027-02-28",
      "safety_confirmed": true,
      "ec_name": "王女士",
      "ec_relation": "配偶",
      "id_type": "id_card",
      "id_number": "310101198802025678",
      "id_number_masked": "3101********5678",
      "phone": "13600002222",
      "phone_masked": "136****2222",
      "ec_phone": "13600003333",
      "ec_phone_masked": "136****3333"
    }
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 会员不存在 |
| 40900 | 409 | 有效期结束日不能早于开始日 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/members/{member_id}/audit
**用途**：查询该会员的敏感信息访问记录。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| member_id | path | int | 是 | 会员主键 id |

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
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 4xx | 通用业务错误（如 HTTP 异常转换而来） |
| 40100 | 401 | 未登录或身份已失效 |
| 40300 | 403 | 没有权限执行该操作 |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法（FastAPI 请求体校验失败） |
