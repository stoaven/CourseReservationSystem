# 教练端 接口文档

本模块是教练/运营在现场使用的一组接口：查看某天全部预约、打开点名页按艇分组核对、点名核销（到 / 缺勤）、现场把会员改派到另一条空闲艇、批量取消预约（可按时间片整段取消并联动发布公告），以及管理自己在各时间片的私教开放状态（关闭时段会级联取消已有私教预约并给会员发改约邀请）。

## 认证

- **教练**：`Member.is_coach == true` 的账号。本模块所有接口都要求 `Authorization: Bearer <token>`，令牌由 `POST /api/auth/login` 签发。
- **会员**：不可访问本模块接口；非教练身份调用返回 `40100`（提示「当前账号不是教练」）。
- 教练端取消预约不受会员侧的取消截止时间限制，可替代会员端取消接口使用。

## 接口

### GET /api/coach/daily
**用途**：查询某日的全部预约（自由训练与私教），按时间片顺序、预约 id 排序平铺返回。
**权限**：教练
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
      {
        "id": 8801,
        "time_slot_id": 501,
        "start_text": "09:00",
        "end_text": "10:00",
        "kind": "private",
        "kind_text": "私教课",
        "boat_type_name": "双人皮划艇",
        "boat_type_code": "K2",
        "boat_code": "K2-007",
        "actual_name": "张小雨",
        "actual_is_guest": false,
        "booked_by_name": "张小雨",
        "coach_name": "陈教练",
        "is_proxy": false,
        "status": "booked",
        "status_text": "已预约"
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 42200 | 422 | 请求参数不合法 |

> `kind` 取值 `private`（私教课）/ `free`（自由训练）；`status` 取值 `booked` / `attended` / `absent` / `cancelled` / `adjusted`。

---

### GET /api/coach/slots/{slot_id}/rollcall
**用途**：点名页数据。按艇分组列出该时段所有有效预约，并给出该时段还空闲的艇供改派。当日没有任何在场教练时拒绝点名。
**权限**：教练
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| slot_id | path | int | 是 | 时间片 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "slot_id": 501,
    "slot_text": "2026-05-10 09:00-10:00",
    "boats": [
      {
        "boat_id": 207,
        "boat_code": "K2-007",
        "boat_type_name": "双人皮划艇",
        "count": 1,
        "bookings": [
          {
            "id": 8801,
            "actual_name": "张小雨",
            "actual_is_guest": false,
            "booked_by_name": "张小雨",
            "is_proxy": false,
            "status": "booked",
            "status_text": "已预约"
          }
        ]
      }
    ],
    "free_boats": [
      { "id": 208, "boat_code": "K2-008", "boat_type_name": "双人皮划艇" }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 40400 | 404 | 时间片不存在 |
| 40900 | 409 | 当日没有在场的教练，无法点名 |
| 42200 | 422 | 请求参数不合法 |

> 参与分组的预约状态包括 `booked`、`attended`、`absent`、`adjusted`（已取消的不会出现）。`free_boats` 只包含状态为 `in_service` 且当日未被标记不可用的艇。

---

### POST /api/coach/bookings/{booking_id}/checkin
**用途**：点名核销，把一条预约标记为到课或缺勤，并记录核销人与核销时间。
**权限**：教练
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| booking_id | path | int | 是 | 预约主键 id |
| status | body | string | 是 | 核销结果，只能是 `attended`（到课）或 `absent`（缺勤） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "status": "attended" }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 40400 | 404 | 预约不存在 |
| 40900 | 409 | 核销状态只能是 attended 或 absent |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/coach/bookings/{booking_id}/adjust
**用途**：现场调整艇位，把会员改派到同艇型的另一条空闲艇（不计缺勤）。目标艇被占用或艇型不一致时拒绝。
**权限**：教练
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| booking_id | path | int | 是 | 预约主键 id |
| boat_id | body | int | 是 | 目标艇 id（须与原预约同艇型） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "boat_code": "K2-008", "status": "adjusted" }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 40400 | 404 | 预约不存在 |
| 40400 | 404 | 艇不存在 |
| 40400 | 404 | 时间片不存在 |
| 40900 | 409 | 只能改派到同一艇型 |
| 40900 | 409 | 该艇已被占用 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/coach/bookings/cancel
**用途**：教练/运营取消预约。支持单个/多个预约 id，也支持按时间片整段取消；可同时联动发布一条公告通知会员。
**权限**：教练
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| booking_ids | body | int[] | 否 | 要取消的预约 id 列表，默认空数组 |
| slot_id | body | int \| null | 否 | 时间片 id；传入后该时段所有 `booked` 状态的预约一并取消 |
| reason | body | string \| null | 否 | 取消原因，长度 ≤64 |
| publish_announcement | body | boolean | 否 | 是否联动发布公告，默认 `false` |
| announcement_title | body | string \| null | 否 | 公告标题，留空使用默认标题「课程取消通知」 |
| announcement_body | body | string \| null | 否 | 公告正文，留空使用默认文案 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "cancelled": 6, "affected_members": 5 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 40900 | 409 | 没有要取消的预约 |
| 42200 | 422 | 请求参数不合法 |

> `cancelled` 为实际被取消的预约条数，`affected_members` 为受影响的会员数。只有状态为 `booked` 的预约会被取消；每个受影响会员会收到一条系统消息。

---

### GET /api/coach/availability
**用途**：查询我在某日的私教时段开放状态与已接单数。
**权限**：教练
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
      {
        "id": 501,
        "start_text": "09:00",
        "end_text": "10:00",
        "open": true,
        "booked_count": 2
      },
      {
        "id": 502,
        "start_text": "10:00",
        "end_text": "11:00",
        "open": false,
        "booked_count": 0
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/coach/availability
**用途**：开关我的私教时段。关闭一个已有预约的时段会级联取消该时段上我的全部私教预约、释放艇位，并给受影响的会员发送改约邀请（本次改约不受提前预约时长限制）。
**权限**：教练
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| date | body | date | 是 | 目标日期 |
| slots | body | object[] | 否 | 时段开关列表，默认空数组；每项包含 `time_slot_id`（时间片 id）与 `open`（是否开放） |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "cascaded_count": 2 }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 当前账号不是教练 |
| 40400 | 404 | 时间片不存在 |
| 42200 | 422 | 请求参数不合法 |

> `cascaded_count` 为因关闭时段而被级联取消的预约条数。

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 4xx | 通用业务错误 |
| 40100 | 401 | 未登录或身份已失效 / 当前账号不是教练 |
| 40300 | 403 | 没有权限执行该操作 |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法 |
