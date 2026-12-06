# Design

## Context

现状（见 `add-rowing-course-booking` 变更）：一条预约独占整艇，`Booking` 唯一索引 `(time_slot_id, boat_id)`，`SlotBoatUsage` 以艇数为容量口径，`allocate_boat` 整艇挑选，取消/修改均为单预约操作。前端：小程序约课页无艇号/座位概念，教练端每日预约按预约行平铺，管理后台首页按预约行展示。

本变更把预约粒度改为座位级，并把日期/形式/教练/取消归属到（时段×艇）。约束：单实例部署；MySQL REPEATABLE READ 下防超卖依赖条件更新 + SAVEPOINT + 唯一索引；时间列 DATETIME(6)；迁移需人工检查与零漂移；小程序需兼容真机旧 JS 引擎（禁对象展开语法）。

## Goals / Non-Goals

- Goals：座位级拼艇、组状态（SlotBoatState）、艇长权限、整组操作、转化与通知、教练端分组、容量座位口径
- Non-Goals：计费/支付、会员自选艇型外的装备管理、跨时段拼课、订阅消息模板变更（沿用占位）

## Decisions

### D1 数据模型：SlotBoatState 为组状态唯一载体
- 新表 `slot_boat_state`：`(time_slot_id, boat_id)` 唯一；`nature`(free|private)、`coach_id`、`coach_position`(int|'follow')；不含艇长字段——艇长由"该艇该时段最早的有效预约"派生（查询 `MIN(booking.id)` per boat），避免双写不一致
- `Booking` 加 `seat_no`（非空，存量 active 置 1）；唯一索引重建为 `(time_slot_id, boat_id, seat_no)`；教练唯一索引放宽为 `(coach_id, time_slot_id, boat_id)` + 服务层校验一教练一时段一艇
- 为什么不把属性放 Booking：属性随艇不随人（Q5 固化），单行取消不能改变它；派生（从成员预约推导）在整艇取消/部分取消的过渡态会产生歧义，显式状态表最直接

### D2 占座与并发
- 提交校验链（单事务）：艇属所选艇型且 in_service 且当日无不可用 → 组状态判定（见 D3）→ 目标座位空闲 → 教练位号校验 → `slot_boat_usage` 条件更新（座位口径）→ INSERT，SAVEPOINT 包住，唯一索引兜底
- 座位被抢返回明确错误码，前端回座位步骤刷新；同艇型并发由 usage 行锁串行化（沿用现有模式），真 MySQL 压测三场景（同座/同艇异座/跨艇）

### D3 组状态判定（单函数收敛）
所有预约读写入口先经 `resolve_boat_group(slot_id, boat_id)`：
1. 无状态：按当前预约的形式确立（第一条预约=艇长）
2. 有状态：固化（取消不改），活跃预约归零时惰性清除
3. 私教艇：后续预约强制 private + 绑定教练；自由艇新约私教 → 仅艇长可发起转化（确认后整组转化+逐人消息），非艇长沿 free
- 取消截止：`can_member_cancel` 的 scope 改从组状态取（私教 24h/自由 4h）

### D4 整组操作
- 整组改期/改型/迁艇：单事务内全组 `UPDATE`，目标校验（余位容纳全组+教练、教练档期一艇、目标组状态兼容），成功后逐人发 `booking_moved` 消息
- 勾选取消：批量调用单预约取消（复用现有 cancel 逻辑与通知），全选时额外清组状态释放教练
- 转化（自由↔私教）：整组 UPDATE form 相关字段 + 状态表改写 + 逐人 `booking_converted` 消息

### D5 接口
- 新增 `GET /api/booking/boats`（艇列表+余座+属性）、`GET /api/booking/boat-seats`（座位图+占用者昵称，脱敏）
- 提交/修改请求体加 `boat_id, seat_no, coach_position`；`mine` 加 `boat_code, seat_no, boat_mates, is_captain, coach_position`
- 取消名单 `GET /api/booking/{id}/crew`（成员+可否取消+原因），取消接口支持成员 id 列表

### D6 前端
- 小程序 booking 页两组步骤条（新建/修改顺序不同）；座位图为列表组件（非 canvas）；真机兼容：无对象展开、无可选链
- 我的约课卡片：booked 状态胶囊位置替换为「取消预约」按钮；取消弹窗两形态（艇长名单勾选/非艇长确认）
- 教练端分组：现有每日预约数据按（slot, boat）聚合后渲染；管理后台首页复用 day-band 分块样式按艇分块

### D7 迁移
- alembic 一次迁移：建表 + 加列 + 索引重建 + `slot_boat_usage` 重算 + 存量回填（active booking seat_no=1；有私教预约的艇生成状态行，coach_position 默认 follow）
- 人工检查迁移脚本（DATETIME(6)、server_default 补回）、`alembic check` 零漂移

## Risks / Trade-offs

- 组操作的事务范围大（全组 UPDATE + 逐人消息），失败整体回滚——消息在事务内创建，与取消通知同模式
- 艇长派生查询在每次取消/列表时执行，量级小（单艇成员≤8），可接受
- 存量整艇预约迁移为 seat_no=1 后，同艇剩余座位开放给拼艇，语义向前兼容
- SQLite 测试语义一致但弱，并发用例标 xfail，真 MySQL 单独验证

## Migration Plan

1. 发版窗口内执行 alembic 迁移（单实例）
2. 上线顺序：迁移 → 后端 → 小程序（旧版小程序在迁移后仅看不到新字段，提交接口仍按旧参数，需后端兼容旧提交体一版）
3. 回滚：迁移向前兼容（旧代码可读新列），回滚代码不回滚迁移

## Open Questions

- 无（交互与规则已在方案评审中与用户逐条确认）
