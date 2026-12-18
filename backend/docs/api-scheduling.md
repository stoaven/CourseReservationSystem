# 排期与艇池 接口文档

本模块是整个约课体系的运营底座：管理后台（`frontend-admin/`，React SPA）在这里维护「有哪些艇型、每型有几条艇、哪条艇哪天不能用」「俱乐部每周哪几个时段开放（三层窗口）、某天有什么例外」「时间片怎么生成、怎么删」「教练某天在不在场、某个时段什么状态」「约课策略参数（提前多久约、多久前不能取消、能否代约、能否带访客）」。会员端与教练端看到的可约时段、余量与可约教练，全部由这里的数据推导而来。

## 认证

本模块全部接口都在 `/api/admin/*` 下，鉴权规则与 `api-membership.md` 相同：

- **管理员** = `Member.is_admin`（`role_bits` 含 4），**不是** `is_coach`。身份读取顺序：HttpOnly Cookie `rowing_admin`（`POST /api/admin/login` 设置）→ 没有再读请求头 `Authorization: Bearer <token>`。
- 未登录 / 令牌无效、过期、密码版本不符（管理员改过该账号密码）→ HTTP 401 JSON，`code=40100`；账号被禁用或没有管理位 → HTTP 403 JSON，`code=40300`「没有管理端权限」。不再有页面重定向。
- 所有 `/api/admin/*` 响应带 `Cache-Control: no-store`；写请求（POST/PUT/DELETE）若带 `Origin`，必须与 `Host` 同源，否则 `403` / `40300`「请求来源不被允许」。
- **会员 / 教练**：不可访问本模块接口。
- 完整、权威的 `/api/admin/*` 清单以 OpenAPI 文档（`GET /openapi.json`）为准；本文件覆盖艇 / 艇型 / 时间窗口 / 时间片 / 教练档期 / 策略，登录态与成员见 `api-membership.md`。

**日期与数字参数的两种错误**：本模块日期/时间多以字符串接收、在路由里手工解析，格式不对返回 HTTP 400 / `code=40000`，文案为「日期格式不对，应为 YYYY-MM-DD」；`days` 越界或非数字返回 400「天数须为 1 到 60 的整数」。只有 `ClubHoursCreate` / `ExceptionCreate` 的字段由 Pydantic 校验，格式不对是 422 / `42200`。

## 接口

### GET /api/admin/boat-types
**用途**：查询全部艇型。`capacity` 是派生值 = 该型在册且 `in_service` 的艇条数，不可直接修改。
**权限**：管理员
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
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

### PUT /api/admin/boat-types/{boat_type_id}
**用途**：修改艇型名称与展示顺序。艇池条数由艇台账派生，**不再接受 `capacity`**（增减艇请用 `/boats`）。只有显式传入的字段会被修改。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_type_id | path | int | 是 | 艇型主键 id |
| name | body | string \| null | 否 | 艇型名称 |
| display_order | body | int \| null | 否 | 展示顺序 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "id": 1 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 艇型不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/boats
**用途**：查询全部艇台账（含停用的）。
**权限**：管理员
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
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

### POST /api/admin/boats
**用途**：新增一条艇台账。空编号不在 schema 里拦（`max_length=32`），交给服务层报 409。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| code | body | string | 是 | 艇编号，长度 ≤32 |
| boat_type_id | body | int | 是 | 所属艇型 id |
| note | body | string \| null | 否 | 备注 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "id": 102 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 艇型不存在 |
| 40900 | 409 | 艇编号不能为空 / 艇编号 xxx 已存在 |
| 42200 | 422 | 请求参数不合法 |

---

### PUT /api/admin/boats/{boat_id}
**用途**：修改艇编号、所属艇型、备注，可选地改状态（`in_service` 在役 / `retired` 停用；不传 `status` 不改）。`code`、`boat_type_id` 必传（整表提交）。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |
| code | body | string | 是 | 艇编号，长度 ≤32 |
| boat_type_id | body | int | 是 | 所属艇型 id |
| note | body | string \| null | 否 | 备注 |
| status | body | string \| null | 否 | `in_service` / `retired`，不传不改 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "id": 101, "code": "K1-001", "boat_type_id": 1, "boat_type_code": "K1", "status": "retired", "note": null } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 艇不存在 / 艇型不存在 |
| 40000 | 400 | 艇状态只能是 可用 或 停用 / 艇型不存在 |
| 40900 | 409 | 艇编号不能为空 / 艇编号 xxx 已存在 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/boats/{boat_id}
**用途**：删除艇台账。该艇还有未取消的预约时拒绝。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": null }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 艇不存在 |
| 40900 | 409 | 该艇有进行中的预约，请先取消或改派后再删除 |

---

### GET /api/admin/boats/unavailable
**用途**：查询「艇当日不可用」记录。只列今天及以后的日期；`bookings` 是当天约在这条艇上的有效预约数——这些预约**不会自动取消**，需另行处理。
**权限**：管理员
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
      { "boat_id": 101, "boat_code": "K1-001", "boat_type_code": "K1", "date": "2026-05-10", "reason": "维修", "bookings": 2 }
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

### POST /api/admin/boats/{boat_id}/unavailable
**用途**：把某条在役艇标记为指定日期（今天及以后）不可用（维修、下水等），并刷新该日各时间片的艇型容量。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |
| date | body | string | 是 | 不可用日期 `YYYY-MM-DD`，今天及以后 |
| reason | body | string \| null | 否 | 不可用原因，≤64 字 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "boat_id": 101, "date": "2026-05-10" } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 艇不存在 |
| 40000 | 400 | 日期格式不对，应为 YYYY-MM-DD / 只能登记今天及以后的日期 / 只能登记在役的艇 / 原因最多 64 个字 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/boats/{boat_id}/unavailable
**用途**：解除某条艇在指定日期的不可用标记，并刷新该日各时间片的艇型容量。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| boat_id | path | int | 是 | 艇主键 id |
| date | query | string | 是 | 需要解除的日期，格式 `YYYY-MM-DD` |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "cleared": true } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 艇不存在 / 不可用记录不存在 |
| 40000 | 400 | 日期格式不对，应为 YYYY-MM-DD |

---

### GET /api/admin/hours
**用途**：「可预约时间范围」页的一次性读取，合并了旧的 `GET /club-hours` 与 `GET /club-hours/exceptions`：
- `weekly`：固定 7 项（周一…周日），每项列出该星期几的**长期**窗口（没有生效日期）及 `enabled`（任一窗口启用即 `true`）；
- `dated`：带 `valid_from` / `valid_to` 的**临时**窗口；
- `exceptions`：日期例外（`closed` 关闭当日 / `extra` 加开时段）；
- `slot_days`：**未来 7 天**已生成的时间片，按天分组，`active_bookings` 为有效预约数，`deletable` 表示能否删除（无人预约）。

读取优先级：日期例外 > 临时窗口 > 长期窗口。
**权限**：管理员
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
    "weekly": [
      { "weekday": 0, "weekday_text": "周一", "enabled": false, "windows": [] },
      {
        "weekday": 5,
        "weekday_text": "周六",
        "enabled": true,
        "windows": [
          { "id": 1, "start_time": "09:00", "end_time": "12:00", "enabled": true }
        ]
      }
    ],
    "dated": [
      { "id": 9, "start_time": "14:00", "end_time": "16:00", "enabled": true, "weekday": 2, "weekday_text": "周三", "valid_from": "2026-06-01", "valid_to": "2026-06-30" }
    ],
    "exceptions": [
      { "id": 3, "date": "2026-05-01", "mode": "closed", "mode_text": "关闭当日", "start_time": null, "end_time": null }
    ],
    "slot_days": [
      {
        "date": "2026-05-08",
        "slots": [
          { "id": 501, "start_text": "09:00", "end_text": "10:00", "deletable": true, "active_bookings": 0 },
          { "id": 502, "start_text": "10:00", "end_text": "11:00", "deletable": false, "active_bookings": 2 }
        ]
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

### POST /api/admin/club-hours
**用途**：新增时间窗口（不传 `valid_from`/`valid_to` 即长期窗口，两个都传即某段日期的临时规则）。窗口时长必须是 2 小时的整数倍。
- **同一（星期几, 开始时间）只存一行**：已存在且生效日期相同的窗口时，本次相当于修改它的结束时间与启用状态；生效日期不同则 409，不会互相覆盖——长期与临时并存请换一个开始时间。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| weekday | body | int | 是 | 星期几，0=周一 … 6=周日，取值 0–6 |
| start_time | body | time | 是 | 开始时间，如 `09:00` |
| end_time | body | time | 是 | 结束时间，如 `12:00` |
| enabled | body | boolean | 否 | 是否启用，默认 `true` |
| valid_from | body | date \| null | 否 | 临时窗口生效开始日；须与 `valid_to` 同时给 |
| valid_to | body | date \| null | 否 | 临时窗口生效结束日；须与 `valid_from` 同时给 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "id": 2 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 窗口时长必须为 2 小时的整数倍 / 临时窗口须同时填写生效起止日期 / 生效结束日期不能早于开始日期 |
| 40900 | 409 | 同一星期几、同一开始时间已有生效日期不同的窗口（文案说明已有哪些、该怎么改） |
| 42200 | 422 | 请求参数不合法（`weekday` 越界、时间格式错等） |

> 时间片**只增不删**：改窗口后旧时间片仍在库里，用 `GET /api/admin/hours` 的 `slot_days` 找出无人的时间片再 `DELETE /api/admin/slots/{slot_id}`。

---

### DELETE /api/admin/club-hours/{window_id}
**用途**：删除某个时间窗口（长期或临时）。已生成的时间片不在这里清理。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| window_id | path | int | 是 | 时间窗口主键 id |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": null }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 时间窗口不存在 |

---

### POST /api/admin/club-hours/exceptions
**用途**：新增一条日期例外。`closed` 表示当天闭馆；`extra` 表示加开时段，必须同时给出起止时间。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | body | date | 是 | 例外日期 |
| mode | body | string | 是 | 例外类型：`closed` / `extra` |
| start_time | body | time \| null | 否 | 加开时段开始时间（`extra` 时必填） |
| end_time | body | time \| null | 否 | 加开时段结束时间（`extra` 时必填） |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "id": 5 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 例外类型只能是 closed 或 extra / 加开时段必须指定起止时间 |
| 42200 | 422 | 请求参数不合法 |

---

### DELETE /api/admin/club-hours/exceptions/{exception_id}
**用途**：删除一条日期例外。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| exception_id | path | int | 是 | 例外主键 id |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": null }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 例外不存在 |

---

### POST /api/admin/slots/generate
**用途**：立即按当前窗口与例外配置生成未来 N 天的时间片（**只增不删**，已存在的跳过）。定时任务每天 03:17 也会滚动生成未来 7 天。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| days | query | string | 否 | 未来天数，默认 7，取值 1–60（非数字或越界返回 400） |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "created": 28 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 天数须为 1 到 60 的整数 |

---

### DELETE /api/admin/slots/{slot_id}
**用途**：删除单个时间片，连同该片的艇额度（`slot_boat_usage`）与教练档期（`coach_slot_state`）。还有「已预约」记录的时间片不能删——先在考勤或约课列表里取消。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| slot_id | path | int | 是 | 时间片主键 id |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": null }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 时间片不存在 |
| 40900 | 409 | 该时段有 N 条预约，请先在考勤或约课列表中取消 |

---

### GET /api/admin/coaches
**用途**：「教练档期」页的矩阵数据：范围内全部教练（`role_bits` 含教练位，按 id 排序）× 时间片（按天分组）的状态，以及每格已预约的私教数。没设置过的格子状态默认 `available`；`private_counts` 只列有预约的格子，前端据此在设「不在场」前弹确认。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| start | query | string | 否 | 起始日期 `YYYY-MM-DD`，默认今天 |
| end | query | string | 否 | 结束日期 `YYYY-MM-DD`，默认同起始日；早于起始日时自动对调 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "start": "2026-05-10",
    "end": "2026-05-10",
    "coaches": [{ "id": 3, "name": "刘教练" }],
    "days": [
      { "date": "2026-05-10", "slots": [{ "id": 501, "start_text": "09:00", "end_text": "10:00" }] }
    ],
    "states": { "3": { "501": "available" } },
    "private_counts": { "3": { "501": 1 } }
  }
}
```
`states` / `private_counts` 的键都是字符串形式的 id（`{教练 id: {时间片 id: 值}}`）。
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 日期格式不对，应为 YYYY-MM-DD |

---

### PUT /api/admin/coaches/{coach_id}/slots
**用途**：管理员代改某教练在某时间片的档期状态。**设为 `absent`（不在场）与教练自己关档走同一条路径**：该教练在这个时间片上的私教预约全部级联取消、释放艇位，并给受影响会员发「请改约」消息（改约不受最小提前时长限制）。`available` / `present_only` 只改状态位。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| coach_id | path | int | 是 | 教练会员 id |
| time_slot_id | body | int | 是 | 时间片 id |
| state | body | string | 是 | 档期状态：`available` 可约 / `present_only` 仅在场 / `absent` 不在场 |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "state": "absent", "cancelled_count": 1, "affected_members": 1 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 未知的状态 |
| 40400 | 404 | 时间片不存在（仅 `absent` 路径校验） |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/coaches/{coach_id}/presence
**用途**：按日期设置某位教练当天**全部**时间片可约（在场）或不在场；不在场同样级联取消当天该教练的私教课并通知会员。`updated` 为改动的时间片数。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| coach_id | path | int | 是 | 教练会员 id |
| date | body | string | 是 | 设置日期 `YYYY-MM-DD` |
| present | body | boolean | 否 | 是否在场，默认 `true` |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "updated": 4 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 日期格式不对，应为 YYYY-MM-DD |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/admin/coaches/bulk-presence
**用途**：按日期批量设置多名教练的到场状态，语义同上（`coach_ids` × 当天全部时间片）。
**权限**：管理员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | body | string | 是 | 设置日期 `YYYY-MM-DD` |
| coach_ids | body | int[] | 否 | 教练会员 id 列表，默认空数组 |
| present | body | boolean | 否 | 是否在场，默认 `true` |

**响应示例**
```json
{ "code": 0, "message": "ok", "data": { "updated": 12 } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40000 | 400 | 日期格式不对，应为 YYYY-MM-DD |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/admin/policy
**用途**：查询约课策略参数（自由训练 free 与私教 private 两个范围各一条）。
**权限**：管理员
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
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |

---

### PUT /api/admin/policy/{scope}
**用途**：修改某个范围的约课策略参数。只更新请求体中显式传入的字段。
**权限**：管理员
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
{ "code": 0, "message": "ok", "data": { "scope": "free" } }
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 未登录 / 登录已过期 |
| 40300 | 403 | 账号被禁用或没有管理端权限 |
| 40400 | 404 | 策略范围只能是 free 或 private |
| 42200 | 422 | 请求参数不合法 |

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 400 | 通用业务错误（`AppError` 默认码：日期格式不对、取值越界、状态不合法等） |
| 40100 | 401 | 未登录或身份已失效 |
| 40300 | 403 | 没有权限执行该操作（含「没有管理端权限」「请求来源不被允许」） |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法（FastAPI 请求体校验失败） |
| 42900 | 429 | 登录尝试次数过多 |
