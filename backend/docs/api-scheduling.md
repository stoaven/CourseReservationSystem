# 排期与艇池 接口文档

本模块是整个约课体系的运营底座：运营在这里维护「有哪些艇型、每型有几条艇、哪条艇哪天不能用」「俱乐部每周哪几个时段开放、某天有什么例外」「时间片怎么生成」「教练某天在不在场、某个时段什么状态」「约课策略参数（提前多久约、多久前不能取消、能否代约、能否带访客）」。会员端与教练端看到的可约时段、余量与可约教练，全部由这里的数据推导而来。

## 认证

- **运营**：`Member.is_coach == true` 的账号（教练同时具备运营权限）。本模块所有接口都要求运营身份，请求头带 `Authorization: Bearer <token>`。
- **会员 / 教练**：不可访问本模块接口。
- 缺少令牌或非运营身份返回 `40100`（提示「没有管理端权限」）。

## 接口

### GET /api/admin/boat-types
**用途**：查询全部艇型及其艇池条数。
**权限**：运营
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
    "items": [
      {
        "id": 1,
        "code": "K1",
        "name": "基础皮划艇",
        "seat_count": 1,
        "oar_count": 2,
        "capacity": 8,
        "display_order": 1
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

### PUT /api/admin/boat-types/{boat_type_id}
**用途**：调整某艇型的艇池条数（capacity），也可改名与调整展示顺序。只有显式传入的字段会被修改。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_type_id | path | int | 是 | 艇型主键 id |
| capacity | body | int \| null | 否 | 艇池条数，≥0 |
| name | body | string \| null | 否 | 艇型名称 |
| display_order | body | int \| null | 否 | 展示顺序 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 1, "capacity": 10 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 艇型不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/boats
**用途**：查询全部艇台账。
**权限**：运营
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
    "items": [
      {
        "id": 101,
        "code": "K1-001",
        "boat_type_id": 1,
        "boat_type_code": "K1",
        "status": "in_service",
        "note": "艇桨已更换"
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

### POST /api/admin/boats
**用途**：新增一条艇台账。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| code | body | string | 是 | 艇编号，长度 1–32 |
| boat_type_id | body | int | 是 | 所属艇型 id |
| note | body | string \| null | 否 | 备注 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 102 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/boats/{boat_id}/unavailable
**用途**：把某条艇标记为指定日期不可用（维修、下水等），并刷新该日各时间片的艇位容量。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |
| date | body | date | 是 | 不可用日期 |
| reason | body | string \| null | 否 | 不可用原因 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "boat_id": 101, "date": "2026-05-10" }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 艇不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/boats/{boat_id}/unavailable
**用途**：解除某条艇在指定日期的不可用标记，并刷新该日各时间片的艇位容量。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |
| date | query | date | 是 | 需要解除的日期，格式 `YYYY-MM-DD` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "cleared": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/club-hours
**用途**：查询每周固定的可预约时间窗口。
**权限**：运营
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
    "items": [
      {
        "id": 1,
        "weekday": 2,
        "start_time": "09:00",
        "end_time": "12:00",
        "enabled": true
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

### POST /api/admin/club-hours
**用途**：新增一个每周时间窗口。窗口时长必须是 2 小时的整数倍。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| weekday | body | int | 是 | 星期几，0=周一 … 6=周日，取值 0–6 |
| start_time | body | time | 是 | 开始时间，如 `09:00` |
| end_time | body | time | 是 | 结束时间，如 `12:00` |
| enabled | body | boolean | 否 | 是否启用，默认 `true` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 2 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40900 | 409 | 窗口时长必须为 2 小时的整数倍 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/club-hours/{window_id}
**用途**：删除某个每周时间窗口。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| window_id | path | int | 是 | 时间窗口主键 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "deleted": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 时间窗口不存在 |

---

### GET /api/admin/club-hours/exceptions
**用途**：查询日期例外（某天闭馆 / 某天加开）。
**权限**：运营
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
    "items": [
      {
        "id": 3,
        "date": "2026-05-01",
        "mode": "closed",
        "start_time": null,
        "end_time": null
      },
      {
        "id": 4,
        "date": "2026-05-02",
        "mode": "extra",
        "start_time": "18:00",
        "end_time": "20:00"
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

### POST /api/admin/club-hours/exceptions
**用途**：新增一条日期例外。`closed` 表示当天闭馆；`extra` 表示加开时段，必须同时给出起止时间。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | body | date | 是 | 例外日期 |
| mode | body | string | 是 | 例外类型：`closed` / `extra` |
| start_time | body | time \| null | 否 | 加开时段开始时间（`extra` 时必填） |
| end_time | body | time \| null | 否 | 加开时段结束时间（`extra` 时必填） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "id": 5 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40900 | 409 | 例外类型只能是 closed 或 extra |
| 40900 | 409 | 加开时段必须指定起止时间 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/club-hours/exceptions/{exception_id}
**用途**：删除一条日期例外。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| exception_id | path | int | 是 | 例外主键 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "deleted": true }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 例外不存在 |

---

### GET /api/admin/slots
**用途**：查询某日已生成的时间片。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | query | date | 是 | 查询日期，格式 `YYYY-MM-DD` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "items": [
      { "id": 501, "date": "2026-05-10", "start_text": "09:00", "end_text": "10:00" },
      { "id": 502, "date": "2026-05-10", "start_text": "10:00", "end_text": "11:00" }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/slots/generate
**用途**：立即生成未来 N 天的时间片（按俱乐部时间窗口与日期例外切分）。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| days | query | int | 否 | 未来天数，默认 14，取值 1–60 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "created": 28 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/coaches/{coach_id}/presence
**用途**：按日期设置某位教练当天是否在场（在场 = 档期状态 `available`，不在场 = `absent`）。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| coach_id | path | int | 是 | 教练会员 id |
| date | body | date | 是 | 设置日期 |
| coach_ids | body | int[] | 否 | 兼容批量字段；本接口以路径中的 coach_id 为准 |
| present | body | boolean | 否 | 是否在场，默认 `true` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "updated": 1 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/coaches/bulk-presence
**用途**：按日期批量设置多名教练的到场状态。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | body | date | 是 | 设置日期 |
| coach_ids | body | int[] | 否 | 教练会员 id 列表，默认空数组 |
| present | body | boolean | 否 | 是否在场，默认 `true` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "updated": 3 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 42200 | 422 | 请求参数不合法 |

---

### PUT /api/admin/coaches/{coach_id}/slots
**用途**：运营代改某教练在某时间片的档期状态。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| coach_id | path | int | 是 | 教练会员 id |
| time_slot_id | body | int | 是 | 时间片 id |
| state | body | string | 是 | 档期状态：`available` / `present_only` / `absent` |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "state": "absent" }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40900 | 409 | 未知状态：xxx |
| 40400 | 404 | 时间片不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/policy
**用途**：查询约课策略参数（自由训练 free 与私教 private 两个范围各一条）。
**权限**：运营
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
    "items": [
      {
        "scope": "free",
        "min_lead_hours": 2,
        "cancel_deadline_hours": 4,
        "max_horizon_days": 14,
        "allow_proxy": true,
        "allow_guest": true,
        "remind_hours_before": 2
      },
      {
        "scope": "private",
        "min_lead_hours": 4,
        "cancel_deadline_hours": 6,
        "max_horizon_days": 30,
        "allow_proxy": true,
        "allow_guest": false,
        "remind_hours_before": 3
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

### PUT /api/admin/policy/{scope}
**用途**：修改某个范围的约课策略参数。只更新请求体中显式传入的字段。
**权限**：运营
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| scope | path | string | 是 | 策略范围，只能是 `free` 或 `private` |
| min_lead_hours | body | int \| null | 否 | 最少提前预约小时数，≥0 |
| cancel_deadline_hours | body | int \| null | 否 | 取消截止小时数，≥0 |
| max_horizon_days | body | int \| null | 否 | 最远可预约天数，≥1 |
| allow_proxy | body | boolean \| null | 否 | 是否允许代约 |
| allow_guest | body | boolean \| null | 否 | 是否允许带访客 |
| remind_hours_before | body | int \| null | 否 | 课前提醒提前小时数，≥0 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "scope": "free" }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 没有管理端权限 |
| 40400 | 404 | 策略范围只能是 free 或 private |
| 42200 | 422 | 请求参数不合法 |

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 4xx | 通用业务错误 |
| 40100 | 401 | 未登录或身份已失效 / 没有管理端权限 |
| 40300 | 403 | 没有权限执行该操作 |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法 |
