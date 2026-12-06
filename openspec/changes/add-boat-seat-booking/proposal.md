# Proposal

## Why

现有预约以整艇为单位：一条艇一个时段只能被一名会员预约，会员无法拼艇训练，也看不到同艇同伴。俱乐部实际训练以"一条艇上的多位成员"为单元（如 AB 两人合练一条 2x、教练带学员整艇教学），需要把预约粒度从"整艇"细化到"座位"，并把日期、形式、教练、取消等训练属性归属到艇上，由艇长统一管理。

## What Changes

- **BREAKING** 预约粒度：一条预约 = 一名会员 × 一艇 × 一个座位（`Booking.seat_no`），唯一索引 `(time_slot_id, boat_id, seat_no)`；不再整艇独占
- **BREAKING** 训练属性归属到艇：新增 `SlotBoatState`（时段×艇），承载属性（自由/私教）、教练、教练位号（座位编号/跟船）、艇长；日期/形式/教练/取消以艇为操作单元
- 约课流程改为：日期→时段→艇型→艇号（`2x-01 · 余2座`）→座位号（座位图，选空座）→形式→（私教：教练→教练位号）→确认；修改流程形式/教练位号在座位之前
- 艇长权限模型：第一位预约者为艇长；艇长可整组改期/改型（整组跟随迁移）、勾选船员名单取消（不可取消者置灰）、发起形式转化（全员同步+系统消息）；非艇长仅可改自己座位、取消自己；非艇长预约沿用艇属性与教练
- 取消截止按艇属性取策略（私教用艇 24h / 自由艇 4h）；教练调整后的预约仍可修改/取消
- 容量口径：`slot_boat_usage.capacity` = 在册艇数 × 座位数，`used` = 已占座位数（含上船教练座）
- 私教教练位：会员在"教练位号"步骤指定座位编号或跟船；跟船不占座；1x 私教仅跟船
- 通知：转化、整组变更、整艇取消按现有系统消息样式逐人发送（新增 booking_converted / booking_moved 类型）
- 教练端按（时段×艇）分组成课展示，点名签到仍按人头逐个操作
- 小程序我的约课卡片：已预约状态胶囊替换为「取消预约」按钮；展示 `2x-01 · #2` 与同艇伙伴昵称；管理后台首页/考勤按艇号分组展示
- 数据迁移：存量 active 预约 `seat_no=1`、有私教预约的艇回填 SlotBoatState、capacity 重算

## Capabilities

### New Capabilities

- `boat-group-booking`: 时段×艇的组预约状态与艇长权限——艇属性（自由/私教、教练、教练位号）的确立/固化/清空、艇长确立与移交、整组改期/改型/整艇取消、转化规则与消息通知

### Modified Capabilities

- `course-booking`: 预约粒度从整艇改为座位级；约课流程增加艇号/座位/教练位号步骤；修改与取消规则改为艇长权限模型；取消截止按艇属性
- `session-scheduling`: 时段额度容量口径从艇数改为座位数（艇数×座位数）；艇台账增删改的库存重算按座位口径
- `messaging`: 新增预约转化、整组变更（改期/改型）、整艇取消三类系统消息的逐人触达
- `attendance`: 教练端每日预约/私教详情按（时段×艇）分组成课展示；点名签到保持按人头

## Impact

- 后端：`models/booking.py`、`models/scheduling.py`（新表 SlotBoatState、索引重建）、`services/booking.py`（submit/modify/cancel 重写为座位与组操作）、`services/scheduling.py`（容量口径）、`routers/booking.py`（新接口 boats/boat-seats、请求体扩展）、`routers/coach.py`（调整挪座、分组数据）、`routers/pages.py` 与管理后台模板（首页/考勤按艇分组）
- 数据库迁移：Booking 加列与索引重建、SlotBoatState 建表、slot_boat_usage 重算（alembic 人工检查 + 零漂移）
- 小程序：`pages/booking`（流程重构）、`pages/my-bookings`（卡片按钮/同艇伙伴）、`pages/coach/*`（分组展示、调整挪座）、`utils/api.js`
- 并发：同座抢占、同艇不同座、跨艇并发需真 MySQL 压测（SQLite 语义一致但弱）
