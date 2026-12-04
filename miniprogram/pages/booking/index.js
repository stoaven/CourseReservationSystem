const api = require('../../utils/api.js');

// 默认值：类型默认自由训练，艇型默认单人双桨，私教默认教练张野
const FREE_STEPS = ['选择时段', '选择类型', '选择艇型'];
const PRIVATE_STEPS = ['选择时段', '选择类型', '选择教练', '选择艇型'];
const DEFAULT_BOAT_TYPE_CODE = '1x';
const DEFAULT_COACH_NAME = '张野';

Page({
  data: {
    step: 0,
    steps: FREE_STEPS,
    dates: [],
    dateIndex: 0,
    slots: [],
    slotIndex: -1,
    types: [
      { key: 'free', label: '自由训练', desc: '自行约艇训练，不指定教练' },
      { key: 'private', label: '私教课', desc: '指定教练一对一' }
    ],
    typeIndex: 0,
    coaches: [],
    coachIndex: -1,
    boatTypes: [],
    boatTypeIndex: -1,
    requireConfirm: false,
    submitting: false,
    editBookingId: null,   // 非空 = 编辑模式
    // 确认预约弹层
    confirmShow: false,
    confirmDetail: [],
    confirmTip: '',
    pendingPayload: null,
    // 错误弹窗
    errorShow: false,
    errorMsg: '',
    // 预约成功弹窗
    okShow: false,
    okMsg: '',
    // 同场伙伴弹窗（选择时段时预览）
    matesShow: false,
    matesText: '',
    matesList: [],
    pendingSlotIndex: -1,
    pendingSelectable: false
  },

  onLoad() {
    this.buildDates();
    // 携带编辑任务进入时，由 enterEditMode 按任务日期拉取，避免两次并发拉取竞态
    if (!getApp().globalData.bookingEdit) {
      this.fetchDateAvailability();
    }
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 1 });
      this.getTabBar().refreshBadge();
    }
    // 我的约课「修改预约」跳转而来：进入编辑模式（回填预约内容）
    var editTask = getApp().globalData.bookingEdit;
    if (editTask) {
      getApp().globalData.bookingEdit = null;
      this.enterEditMode(editTask);
      return;
    }
    // 编辑模式保持不变（退出仅在修改成功后），避免 onShow 二次触发误清编辑任务
    // 从其他页（我的约课取消、后台改动等）切回时刷新时段的冲突与余量状态
    if (!this._editMode && this._slotsInited) {
      this.fetchSlots();
    }
  },

  // 离开约课页（切 tab / 跳转其他页面）即退出编辑模式：
  // 回到本页时 onShow 走普通模式刷新，恢复常规约课状态
  onHide() {
    if (this._editMode) {
      this.exitEditMode();
    }
  },

  /** 编辑模式：回填日期/时段/形式/教练/艇型，提交走 modify 接口 */
  enterEditMode(task) {
    this._editMode = true;
    this._editTask = task;
    this.setData({ editBookingId: task.id, step: 0, slotIndex: -1, boatTypeIndex: -1, typeIndex: task.kind === 'private' ? 1 : 0 });
    this.buildDates(task.date);
    // 按预约日期重新拉时段：fetchSlots 编辑分支会解除原时段置灰并选中它
    this.fetchDateAvailability();
  },

  exitEditMode() {
    this._editMode = false;
    this._editTask = null;
    getApp().exitBookingEdit();
    // okShow 一并关闭：弹窗标题依赖 editBookingId，先关再清可避免
    // 弹窗在退出瞬间从「修改成功」闪成「预约成功」（同一批渲染无中间帧）
    this.setData({ editBookingId: null, okShow: false, step: 0, slotIndex: -1, typeIndex: 0, coachIndex: -1, boatTypeIndex: -1, dateIndex: 0 });
    this.buildDates();
  },

  /** 当前编辑任务：非编辑模式返回 null（回调里安全判空） */
  editTask() {
    return this._editMode ? this._editTask : null;
  },

  buildDates(fromDate) {
    const dates = [];
    const today = fromDate ? new Date(`${fromDate}T00:00:00`) : new Date();
    for (let i = 0; i < 14; i += 1) {
      const d = new Date(today.getTime() + i * 86400000);
      dates.push({
        value: this.fmt(d),
        label: `${d.getMonth() + 1}月${d.getDate()}日 星期${'日一二三四五六'[d.getDay()]}`
      });
    }
    this.setData({ dates });
  },

  fmt(d) {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  },

  /** 逐日可用性：全天不可预约的日期不进入选择列表 */
  fetchDateAvailability() {
    const dates = this.data.dates;
    if (!dates.length) return;
    api
      .slotDates({ start: dates[0].value, end: dates[dates.length - 1].value })
      .then((data) => {
        const openMap = {};
        (data.items || []).forEach((x) => { openMap[x.date] = x.open; });
        const openDays = dates.filter((d) => openMap[d.value]);
        var dateIdx = 0;
        var etD = this.editTask();
        if (etD && etD.date) {
          var want = openDays.findIndex((d) => d.value === etD.date);
          if (want >= 0) { dateIdx = want; }
        }
        this.setData({ dates: openDays, dateIndex: dateIdx });
        this._slotsInited = true;   // 首次初始化完成后，onShow 才接管刷新
        this.fetchSlots();
      })
      .catch(() => this.fetchSlots());
  },


  onDateChange(e) {
    this.setData({ dateIndex: e.detail.value, slotIndex: -1, boatTypeIndex: -1 });
    this.fetchSlots();
  },

  fetchSlots() {
    const date = this.data.dates[this.data.dateIndex];
    if (!date) return;                       // 全部日期不可约时不拉取
    api
      .slots(date.value)
      .then((data) => {
        let slots = data.items || [];
        var etS = this.editTask();
        if (etS) {
          // 编辑模式：仅「正在修改的这条预约」所在时段解除置灰
          // （其他已约时段保持不可选；该时段是自己的预约，允许保留/重选）
          // 就地修改，不用对象展开（真机 JS 引擎兼容）
          slots.forEach((s) => {
            if (s.id === etS.time_slot_id) { s.conflict = false; }
          });
          var at = slots.findIndex((s) => s.id === etS.time_slot_id);
          this.setData({ slots, slotIndex: at });
        } else {
          // 默认选中第一个无冲突的时段
          const firstFree = slots.findIndex((s) => !s.conflict);
          this.setData({ slots, slotIndex: slots.length ? (firstFree >= 0 ? firstFree : -1) : -1 });
        }
        this.refreshBoatTypes();
      })
      .catch(() => {});
  },

  selectSlot(index) {
    this.setData({ slotIndex: index, boatTypeIndex: -1 });
    this.refreshBoatTypes();
  },

  closeMates() {
    const { pendingSlotIndex: index, pendingSelectable } = this.data;
    this.setData({ matesShow: false });
    if (pendingSelectable && index >= 0) this.selectSlot(index);
  },

  noop() {},

  onSlotChange(e) {
    const index = Number(e.currentTarget.dataset.index);
    const slot = this.data.slots[index];
    if (!slot) return;
    // 点时段先展示同场伙伴；无冲突的时段在关闭弹窗后正式选中，
    // 冲突时段（已有自己的预约）仅查看，不选中
    const selectable = !slot.conflict;
    this.setData({ pendingSlotIndex: index, pendingSelectable: selectable });
    api
      .slotMates(slot.id)
      .then((data) => {
        const dateLabel = this.data.dates[this.data.dateIndex].label;
        this.setData({
          matesShow: true,
          matesText: `${dateLabel} ${slot.start_text} - ${slot.end_text}`,
          matesList: data.items || []
        });
      })
      .catch(() => {
        // 接口失败不阻塞约课流程：可选中时直接选中
        if (selectable) this.selectSlot(index);
      });
  },

  selectSlot(index) {
    this.setData({ slotIndex: index, boatTypeIndex: -1 });
    this.refreshBoatTypes();
  },

  closeMates() {
    const { pendingSlotIndex: index, pendingSelectable } = this.data;
    this.setData({ matesShow: false });
    if (pendingSelectable && index >= 0) this.selectSlot(index);
  },

  noop() {},

  onTypeChange(e) {
    const typeIndex = Number(e.currentTarget.dataset.index);
    const type = this.data.types[typeIndex];
    const steps = type.key === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({ typeIndex, coachIndex: -1, boatTypeIndex: -1, steps });
    if (type.key === 'private') {
      this.fetchCoaches();
    } else {
      this.setData({ coaches: [] });
      this.refreshBoatTypes();
    }
  },

  onCoachTap(e) {
    this.setData({ coachIndex: Number(e.currentTarget.dataset.index) });
  },

  onBoatTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.boatTypes[index];
    if (item.sold_out) {
      wx.showToast({ title: '该艇型已约满', icon: 'none' });
      return;
    }
    this.setData({ boatTypeIndex: index });
  },

  fetchCoaches() {
    const slot = this.currentSlot();
    if (!slot) return;
    api
      .coaches(slot.id)
      .then((data) => {
        const coaches = data.items || [];
        let coachIndex = -1;
        var etC = this.editTask();
        if (etC && etC.coach_id) {
          var ci = coaches.findIndex((c) => c.id === etC.coach_id);
          if (ci >= 0) { coachIndex = ci; }
        } else {
          const idx = coaches.findIndex(
            (c) => c.name === DEFAULT_COACH_NAME && !c.already_booked
          );
          if (idx >= 0) coachIndex = idx;
        }
        this.setData({ coaches, coachIndex });
      })
      .catch(() => {});
  },

  refreshBoatTypes() {
    const slot = this.currentSlot();
    if (!slot) return;
    api
      .boatTypes(slot.id)
      .then((data) => {
        // 就地补 sold_out，不用对象展开（真机兼容）
        const items = data.items || [];
        items.forEach((t) => { t.sold_out = t.remaining <= 0; });
        let boatTypeIndex = -1;
        var etB = this.editTask();
        if (etB && etB.boat_type_id) {
          var bi = items.findIndex((t) => t.id === etB.boat_type_id);
          if (bi >= 0) { boatTypeIndex = bi; }
        } else {
          const idx = items.findIndex((t) => t.code === DEFAULT_BOAT_TYPE_CODE);
          if (idx >= 0 && !items[idx].sold_out) boatTypeIndex = idx;
        }
        this.setData({ boatTypes: items, boatTypeIndex });
      })
      .catch(() => {});
  },

  currentSlot() {
    const { slots, slotIndex } = this.data;
    return slotIndex >= 0 ? slots[slotIndex] : null;
  },

  noop() {},

  next() {
    const { step, slotIndex, typeIndex, coachIndex, boatTypeIndex } = this.data;
    const type = this.data.types[typeIndex];
    if (step === 0) {
      if (slotIndex < 0) {
        wx.showToast({ title: '请选择时段', icon: 'none' });
        return;
      }
      this.setData({ step: 1 });
      return;
    }
    if (step === 1) {
      if (typeIndex < 0) {
        wx.showToast({ title: '请选择课程类型', icon: 'none' });
        return;
      }
      if (type.key === 'private') {
        this.setData({ step: 2 });
      } else {
        this.setData({ step: 3 });
      }
      return;
    }
    if (step === 2) {
      if (coachIndex < 0) {
        wx.showToast({ title: '请选择教练', icon: 'none' });
        return;
      }
      this.setData({ step: 3 });
      return;
    }
    if (step === 3 && boatTypeIndex < 0) {
      wx.showToast({ title: '请选择艇型', icon: 'none' });
      return;
    }
  },

  prev() {
    const { step, typeIndex } = this.data;
    if (
      step === 3 &&
      typeIndex >= 0 &&
      this.data.types[typeIndex].key === 'free'
    ) {
      this.setData({ step: 1 });
      return;
    }
    this.setData({ step: Math.max(0, step - 1) });
  },

  /** 第一步：点「确认预约」→ 弹出详情确认层（此时尚未落库） */
  submit() {
    const slot = this.currentSlot();
    const type = this.data.types[this.data.typeIndex];
    const boatType = this.data.boatTypes[this.data.boatTypeIndex];
    const coach = this.data.coachIndex >= 0 ? this.data.coaches[this.data.coachIndex] : null;
    if (!slot || !type || !boatType) {
      wx.showToast({ title: '请先完成选择', icon: 'none' });
      return;
    }

    const payload = {
      time_slot_id: slot.id,
      boat_type_id: boatType.id,
      kind: type.key
    };
    if (type.key === 'private') {
      payload.coach_id = coach.id;
    }

    // 星期由日期算出，用于确认层的大字展示
    const week = '日一二三四五六'[new Date(`${slot.date}T00:00:00`).getDay()];
    const detail = {
      dateText: `${slot.date} 周${week}`,
      timeText: `${slot.start_text} - ${slot.end_text}`,
      rows: (function () {
        // 条件插入教练行，不用数组展开（真机兼容）
        var rows2 = [
          { label: '形式', value: type.label }
        ];
        if (coach) { rows2.push({ label: '教练', value: coach.name }); }
        rows2.push({ label: '艇型', value: `${boatType.name}（${boatType.code}）` });
        return rows2;
      })()
    };

    // 取消截止提示：按所选训练形式取对应的策略文案
    const cancelText =
      type.key === 'private' ? slot.cancel_before_private : slot.cancel_before_free;

    this.setData({
      confirmShow: true,
      confirmDetail: detail,
      confirmTip: cancelText,
      pendingPayload: payload
    });
  },

  /** 用户取消：只关弹层，不做任何事 */
  cancelConfirm() {
    this.setData({ confirmShow: false, pendingPayload: null });
  },

  /** 用户确认：才真正落库 */
  confirmBooking() {
    const payload = this.data.pendingPayload;
    if (!payload) return;
    this.setData({ confirmShow: false });
    this.doSubmit(payload);
  },

  /** 第二步：落库（含「约完不可取消」的二次确认） */
  doSubmit(payload) {
    this.setData({ submitting: true });
    if (this._editMode) {
      api
        .modifyBooking(this.editTask().id, payload)
        .then(() => {
          this.setData({
            submitting: false,
            okShow: true,
            okMsg: '预约已修改，将回到我的约课'
          });
        })
        .catch((e) => {
          this.setData({ submitting: false });
          wx.showToast({ title: e.message || '修改失败', icon: 'none' });
        });
      return;
    }
    api
      .submitBooking(payload)
      .then((data) => {
        if (data.requires_confirm) {
          this.setData({ requireConfirm: true });
          wx.showModal({
            title: '请确认',
            content: '该预约已临近开始时间，预约后不可取消。确认预约？',
            confirmText: '确认预约',
            success: (r) => {
              if (r.confirm) {
                payload.confirm_locked = true;   // 就地补标记，不用对象展开（真机兼容）
                this.doSubmit(payload);
              } else {
                this.setData({ submitting: false });
              }
            }
          });
          return;
        }
        // 预约成功改白色弹窗（与全站弹窗一致），点「知道了」回到步骤1
        this.setData({
          submitting: false,
          requireConfirm: false,
          okShow: true,
          okMsg: '预约已完成，将回到第一步继续预约'
        });
      })
      .catch((e) => {
        this.setData({
          submitting: false,
          errorShow: true,
          errorMsg: (e && e.message) || '预约失败，请稍后重试'
        });
      });
  },

  closeError() {
    // 关弹窗并回到步骤1（选择时段），刷新余量方便重新选
    this.setData({ errorShow: false, step: 0, slotIndex: -1 });
    this.fetchSlots();
  },

  /** 预约成功弹窗确认：回步骤1并刷新时段余量 */
  okConfirm() {
    if (this._editMode) {
      this.exitEditMode();
      // my-bookings 不在 tabBar（从「我的」页进入），必须 navigateTo，switchTab 会静默失败
      wx.navigateTo({ url: '/pages/my-bookings/index' });
      return;
    }
    this.setData({ okShow: false, step: 0, slotIndex: -1 });
    this.fetchSlots();
  },

  noop() {}
});
