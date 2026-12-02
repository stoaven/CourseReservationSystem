# 会员约课 接口文档

本模块是会员端的约课主流程：先查某天有哪些可约时段，再看每个时段各艇型还剩几条艇、能约哪些教练，然后提交预约（或提交代约/访客预约），最后在「我的约课」里按今天 / 即将到来 / 历史分组查看并取消。所有预约都会受运营端配置的约课策略约束（最早提前多久、最远约多少天、多久前不能取消、能否代约、能否带访客）。

## 认证

- **会员**：全部接口都要求 `Authorization: Bearer <token>`，令牌由 `POST /api/auth/login` 签发。
- **教练 / 运营**：教练与运营账号同样是 `Member` 记录，也可以调用本模块（教练取消预约请使用教练端接口，不受会员侧取消截止限制）。
- 缺少令牌或令牌失效返回 `40100`。

## 接口

### GET /api/booking/slots
**用途**：查询某一天的所有可约时段及其剩余艇数摘要。
**权限**：会员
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
        "date": "2026-05-10",
        "start_text": "09:00",
        "end_text": "10:00",
        "remaining_text": "剩 8 条艇"
      },
      {
        "id": 502,
        "date": "2026-05-10",
        "start_text": "10:00",
        "end_text": "11:00",
        "remaining_text": "剩 3 条艇"
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/booking/boat-types
**用途**：查询某个时间片下各艇型的剩余可约条数（库存维度）。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| slot_id | query | int | 是 | 时间片 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "slot_id": 501,
    "items": [
      {
        "id": 1,
        "code": "K1",
        "name": "基础皮划艇",
        "seat_count": 1,
        "remaining": 5,
        "capacity": 8
      },
      {
        "id": 2,
        "code": "K2",
        "name": "双人皮划艇",
        "seat_count": 2,
        "remaining": 0,
        "capacity": 4
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 40400 | 404 | 时间片不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### GET /api/booking/coaches
**用途**：查询某个时间片可以接私教的教练（档期状态为 `available`）。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| slot_id | query | int | 是 | 时间片 id |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "items": [
      {
        "id": 3,
        "name": "陈教练",
        "subtitle": "本时段已接 2 单",
        "already_booked": true
      },
      {
        "id": 7,
        "name": "刘教练",
        "subtitle": "本时段已接 0 单",
        "already_booked": false
      }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 40400 | 404 | 时间片不存在 |
| 42200 | 422 | 请求参数不合法 |

---

### POST /api/booking
**用途**：提交一次预约。支持自由训练、指定私教教练、代约其他会员（代约访客）。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| time_slot_id | body | int | 是 | 时间片 id |
| boat_type_id | body | int | 是 | 艇型 id |
| coach_id | body | int \| null | 否 | 私教教练 id；不传即为自由训练 |
| actual_user_id | body | int \| null | 否 | 代约时的实际会员 id；传了则预约挂在该会员名下 |
| actual_name | body | string \| null | 否 | 代约访客姓名，长度 ≤64 |
| guest_confirmed | body | boolean | 否 | 是否已确认该访客符合上船条件；访客预约时必须为 `true` |
| confirm_locked | body | boolean | 否 | 二次确认标记：已进入「约完即不可取消」的时段时置 `true` 以跳过二次确认 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": { "booking_id": 8801, "requires_confirm": false }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 40400 | 404 | 时间片不存在 |
| 40400 | 404 | 艇型不存在 |
| 40400 | 404 | 被帮会员不存在 |
| 40400 | 404 | 教练不存在 |
| 40900 | 409 | 该时段需提前 N 小时预约 |
| 40900 | 409 | 最多只能预约 N 天内的课程 |
| 40900 | 409 | 代约访客需要确认该学员符合上船条件 |
| 40900 | 409 | 会员资格已过期，无法预约 |
| 40900 | 409 | 请先确认水上活动安全须知 |
| 40900 | 409 | 该艇型已约满 |
| 42200 | 422 | 请求参数不合法 |

> 当预约已接近取消截止时间时，接口先返回 `{"requires_confirm": true}`（不含 `booking_id`），客户端需弹二次确认后带 `confirm_locked: true` 再次提交。

---

### GET /api/booking/mine
**用途**：我的约课，按今天 / 即将到来 / 历史三组返回。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| limit | query | int | 否 | 最多返回条数，默认 200，取值 1–500 |

**响应示例**
```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "groups": [
      {
        "key": "today",
        "label": "今天",
        "items": [
          {
            "id": 8801,
            "time_slot_id": 501,
            "date": "2026-05-10",
            "date_text": "2026-05-10",
            "start_text": "09:00",
            "end_text": "10:00",
            "kind": "private",
            "kind_text": "私教课",
            "boat_type_name": "双人皮划艇",
            "boat_type_code": "K2",
            "boat_code": "K2-007",
            "coach_name": "陈教练",
            "actual_name": "张小雨",
            "actual_is_guest": false,
            "booked_by_name": "张小雨",
            "is_proxy": false,
            "status": "booked",
            "status_text": "已预约",
            "can_cancel": true,
            "lock_hint": ""
          }
        ]
      },
      { "key": "upcoming", "label": "即将到来", "items": [] },
      { "key": "history", "label": "历史", "items": [] }
    ]
  }
}
```
**错误码**
| code | HTTP | 含义 |
|---|---|---|
| 40100 | 401 | 缺少登录令牌 / 会员身份不可用 |
| 42200 | 422 | 请求参数不合法 |

> `status` 取值：`booked`（已预约）、`attended`（已签到）、`absent`（缺勤）、`cancelled`（已取消）、`adjusted`（教练调整）。`can_cancel` 与 `lock_hint` 依据约课策略计算；`lock_hint` 非空表示不可取消及原因。

---

### POST /api/booking/{booking_id}/cancel
**用途**：会员取消自己的预约。取消会释放艇位，并受取消截止时间限制。
**权限**：会员
**请求参数**
| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| booking_id | path | int | 是 | 预约主键 id |
| reason | body | string \| null | 否 | 取消原因，长度 ≤64 |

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
| 40400 | 404 | 预约不存在 |
| 40900 | 409 | 这不是你的预约 |
| 40900 | 409 | 该预约需提前 N 小时取消 |
| 42200 | 422 | 请求参数不合法 |

---

## 通用错误码

所有接口共用统一响应信封 `{"code": 0, "message": "ok", "data": ...}`。错误时 `code` 非 0：

| code | HTTP | 含义 |
|---|---|---|
| 40000 | 4xx | 通用业务错误 |
| 40100 | 401 | 未登录或身份已失效 |
| 40300 | 403 | 没有权限执行该操作 |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突 |
| 42200 | 422 | 请求参数不合法 |
