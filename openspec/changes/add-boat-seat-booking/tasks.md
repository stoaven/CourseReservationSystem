# Tasks

## 1. 数据模型与迁移

- [x] 1.1 `models/booking.py`：Booking 加 `seat_no`（非空默认 1）；唯一索引重建为 `(time_slot_id, boat_id, seat_no)`；教练唯一索引放宽为 `(coach_id, time_slot_id, boat_id)`
- [x] 1.2 `models/scheduling.py`：新表 `SlotBoatState`（(time_slot_id, boat_id) 唯一、nature、coach_id、coach_position）
- [x] 1.3 `services/scheduling.py`：`create_boat/delete_boat/update_boat` 库存重算改座位口径（艇数×座位数）
- [x] 1.4 alembic 迁移：建表、加列、索引重建、`slot_boat_usage` 存量重算、active 预约 seat_no=1、私教艇回填组状态（coach_position=follow）；人工检查脚本（DATETIME(6)、server_default 补回）后 `alembic upgrade head && alembic check` 零漂移
- [x] 1.5 迁移后全量 pytest 通过（存量用例适配容量口径）

## 2. 组状态服务（boat-group）

- [x] 2.1 新建 `services/boat_group.py`：`resolve_boat_group`（确立/固化/惰性清空）、艇长派生（最早有效预约）、`can_member_cancel` 改按组属性取 scope
- [x] 2.2 转化服务：艇长发起自由↔私教整组转化（确认由前端承担），整组字段变更 + 逐人 `booking_converted` 消息
- [x] 2.3 整组变更服务：改期/改型/迁艇（目标校验：余位容纳全组+教练、教练档期一艇、目标组兼容），整组 UPDATE + 逐人 `booking_moved` 消息，失败回滚
- [x] 2.4 单元测试：属性确立/固化/清空、艇长派生与移交、非艇长沿属性、私教艇锁定、取消截止按艇属性、转化双向

## 3. 预约服务座位化

- [x] 3.1 `submit_booking` 重写：必传 boat_id+seat_no；校验链（艇合法性→组判定→座位空闲→教练位号→usage 条件更新→INSERT SAVEPOINT）；座位被抢返回明确错误码
- [x] 3.2 `modify_booking` 重写：艇长整组迁移 / 非艇长仅自己座位；教练位号变更；adjusted 预约可修改且修改后状态回 booked 清点名
- [x] 3.3 取消改造：非艇长仅自己；艇长勾选成员批量取消（复用 cancel_booking 逐人通知）；整艇取消清组状态释放教练
- [x] 3.4 `allocate_boat` 移除，占用/释放计算改座位口径（含教练座）
- [x] 3.5 真 MySQL 并发压测：同座抢占、同艇异座、跨艇并发（SQLite 用例标 xfail）

## 4. 接口层

- [x] 4.1 `GET /api/booking/boats`（艇列表：编号、余座、属性）
- [x] 4.2 `GET /api/booking/boat-seats`（座位图：座位号、占用者昵称/教练：X/(代XX)）
- [x] 4.3 提交/修改请求体扩展（boat_id、seat_no、coach_position）；旧提交体兼容一版（无 boat_id 时报引导错误）
- [x] 4.4 `GET /api/booking/mine` 加 boat_code、seat_no、boat_mates、is_captain、coach_position
- [x] 4.5 `GET /api/booking/{id}/crew`（船员名单：昵称、可否取消、原因）；取消接口支持成员 id 列表
- [ ] 4.6 接口契约测试（test_miniprogram_contract.py）同步

## 5. 小程序约课页（pages/booking）

- [x] 5.1 步骤条重构：新建（…艇型→艇号→座位→形式→[教练→教练位号]）、修改（…艇型→艇号→形式→[教练→教练位号]→座位）
- [x] 5.2 艇号列表（`2x-01 · 余2座`，满员置灰）与座位图组件（已占昵称/教练：X/(代XX)，仅空座可点）
- [x] 5.3 私教分支：教练选择（私教艇锁教练）、教练位号（座位编号/跟船，1x 仅跟船）
- [x] 5.4 确认层/成功弹窗显示"2x-01 · #2"；转化确认文案（艇长改形式时）；座位被抢错误处理（回座位步骤刷新）
- [x] 5.5 编辑模式回填艇号/座位/教练位号；真机兼容（无对象展开/可选链）与 `node --check`

## 6. 小程序其他页

- [x] 6.1 我的约课：卡片 booked 状态胶囊换「取消预约」按钮；取消弹窗两形态（艇长名单勾选置灰/非艇长确认）；展示 `2x-01 · #2`、同艇伙伴、艇长标识、转化来源标注
- [ ] 6.2 教练每日预约（coach/daily）与私教详情（coach/bookings）：按（时段×艇）分组成课，学员行座位号与来源
- [ ] 6.3 教练点名（coach/checkin）：按人头核销不变；现场调整改选目标艇挪座（最小空座）
- [x] 6.4 `utils/api.js` 新接口封装；各页 `node --check`

## 7. 管理后台 SSR

- [ ] 7.1 首页今日约课：按艇号分块（day-band 样式），行显示 #座位号；「显示已取消」开关逻辑不变
- [ ] 7.2 考勤报表：艇号列显示 `2x-01 · #2`
- [ ] 7.3 模板与 admin.css 版本号升级（?v=N）

## 8. 验证与收尾

- [ ] 8.1 全量 pytest + ruff 通过；Jinja 模板渲染检查
- [ ] 8.2 真机验证清单：拼艇流程、艇长/非艇长取消与修改、转化消息、教练端分组与挪座、并发提示
- [ ] 8.3 部署说明补充：迁移执行、单实例重启、旧客户端兼容一版
