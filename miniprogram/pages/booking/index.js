const api = require('../../utils/api.js');

// 默认值：类型默认自由训练，艇型默认单人双桨，私教默认教练张野
const FREE_STEPS = ['选择时段', '选择艇型', '选择艇号', '选择形式', '我的位号'];
const PRIVATE_STEPS = ['选择时段', '选择艇型', '选择艇号', '选择形式', '选择教练', '教练位号', '我的位号'];
// 加入已被认领的艇：形式/教练/教练位随艇长已定，跳过形式与教练位号步骤
const JOIN_FREE_STEPS = ['选择时段', '选择艇型', '选择艇号', '我的位号'];
const JOIN_PRIVATE_STEPS = ['选择时段', '选择艇型', '选择艇号', '选择教练', '我的位号'];
const DEFAULT_BOAT_TYPE_CODE = '1x';
const DEFAULT_COACH_NAME = '张野';

Page({
  data: {
    statusBarHeight: 20,
    navTotalHeight: 64,
    menuShow: false,
    isCoach: false,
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
    // 座位级：艇号列表 / 座位图 / 教练位号选项
    boats: [],
    boatIndex: -1,
    seats: [],
    seatIndex: -1,
    seatMap: {},
    positions: [],
    positionIndex: -1,
    boatNature: null,
    isMeCaptain: false,
    coachLocked: false,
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
    mateGroups: [],
    pendingSlotIndex: -1,
    pendingSelectable: false
  },

  onLoad() {
    // 自定义导航：状态栏高度 + 44px 导航栏
    try {
      var win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
      var statusBarHeight = win.statusBarHeight || 20;
      this.setData({
        statusBarHeight: statusBarHeight,
        navTotalHeight: statusBarHeight + 44,
        isCoach: !!(getApp().globalData && getApp().globalData.isCoach)
      });
    } catch (e) {
      // ignore
    }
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
    const steps = task.kind === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({
      editBookingId: task.id,
      step: 0,
      slotIndex: -1,
      boatTypeIndex: -1,
      boatIndex: -1,
      seatIndex: -1,
      positionIndex: -1,
      typeIndex: task.kind === 'private' ? 1 : 0,
      steps
    });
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


  /** 同场伙伴：按艇分组的行数据（每行最多 3 个名字，教练附后） */
  buildMateGroups(data) {
    const groups = data.groups || [];
    return groups.map((g) => {
      // 私教组：组头带教练名（自己是教练时显示「我」）；
      // 教练位为座位编号（上船）时成员名单含教练
      var coachLabel = g.coach_is_me ? "我" : g.coach_name;
      var header = g.boat_type_code + " · " + g.kind_text;
      var boards = false;
      if (g.kind_text === "私教课" && coachLabel) {
        header += " · " + coachLabel;
        boards = g.coach_position !== "follow";
      }
      const names = (g.names || []).map((n) => {
        var text;
        if (n.is_me) {
          text = n.is_captain ? "我*" : "我";
        } else {
          var nick = n.nickname || n.name;
          text = n.is_captain ? nick + "*" : nick;
        }
        return { text: text };
      });
      if (boards) { names.push({ text: coachLabel }); }
      // 名字不分行：单行流式排布，放不下自然换行
      return { header: header, names: names };
    });
  },

  openMenu() {
    this.setData({ menuShow: true });
  },

  closeMenu() {
    this.setData({ menuShow: false });
  },

  goDaily() {
    this.setData({ menuShow: false });
    wx.navigateTo({ url: '/pages/coach/daily/index' });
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
          mateGroups: this.buildMateGroups(data)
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

  openMenu() {
    this.setData({ menuShow: true });
  },

  closeMenu() {
    this.setData({ menuShow: false });
  },

  goDaily() {
    this.setData({ menuShow: false });
    wx.navigateTo({ url: '/pages/coach/daily/index' });
  },

  noop() {},

  onKindChange(e) {
    const index = Number(e.currentTarget.dataset.index);
    const type = this.data.types[index];
    // 私教课用艇：形式整体锁定（两个选项都不可选）
    if (this.data.boatNature === 'private') {
      wx.showToast({ title: '私教课用艇，形式为私教课', icon: 'none' });
      return;
    }
    // 自由艇转私教仅艇长可发起
    if (type.key === 'private' && this.data.boatNature === 'free' && !this.data.isMeCaptain) {
      wx.showToast({ title: '转私教课需由艇长操作', icon: 'none' });
      return;
    }
    const steps = type.key === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({ typeIndex: index, coachIndex: -1, positionIndex: -1, steps });
  },

  onCoachTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.coaches[index];
    if (this.data.coachLocked) {
      wx.showToast({ title: '本艇已绑定教练', icon: 'none' });
      return;
    }
    if (item && item.available === false) {
      wx.showToast({ title: item.subtitle || '该教练该时段不可选', icon: 'none' });
      return;
    }
    this.setData({ coachIndex: index });
  },

  onBoatTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.boatTypes[index];
    if (item.sold_out) {
      wx.showToast({ title: '该艇型已约满', icon: 'none' });
      return;
    }
    this.setData({ boatTypeIndex: index, boatIndex: -1, seats: [], seatIndex: -1, seatMap: {}, boatNature: null, isMeCaptain: false });
  },

  // 艇号选择（step 2）
  onShipTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.boats[index];
    if (!item || item.remaining_seats === 0) {
      wx.showToast({ title: '该艇已满', icon: 'none' });
      return;
    }
    this.setData({ boatIndex: index, seatIndex: -1, seats: [], seatMap: {} });
  },

  // 座位选择（step 3）：只能点空座
  onSeatTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.seats[index];
    if (!item || item.occupied) {
      wx.showToast({ title: '该座位已被占用', icon: 'none' });
      return;
    }
    this.setData({ seatIndex: index });
  },

  // 教练位号选择（step 6）
  onPositionTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.positions[index];
    if (item && item.disabled) {
      wx.showToast({ title: '该座位已被占用', icon: 'none' });
      return;
    }
    this.setData({ positionIndex: index });
  },

  // 拉取艇号列表（step 2 数据）
  fetchBoats() {
    const slot = this.currentSlot();
    const bt = this.data.boatTypes[this.data.boatTypeIndex];
    if (!slot || !bt) return Promise.resolve();
    return api
      .boats(slot.id, bt.id)
      .then((data) => {
        const boats = data.items || [];
        let boatIndex = -1;
        var etS = this.editTask();
        if (etS && etS.boat_id) {
          var bi = boats.findIndex((b) => b.boat_id === etS.boat_id);
          if (bi >= 0) { boatIndex = bi; }
        } else {
          // 默认选中第一个有余座的艇
          for (var i = 0; i < boats.length; i++) {
            if (boats[i].remaining_seats > 0) { boatIndex = i; break; }
          }
        }
        this.setData({ boats, boatIndex });
        // 编辑模式带出座位
        if (boatIndex >= 0) { this.fetchSeatMap(); }
      })
      .catch(() => {});
  },

  // 拉取座位图（step 3 数据），编辑模式回填座位/形式/教练/位号
  fetchSeatMap() {
    const slot = this.currentSlot();
    const boat = this.data.boats[this.data.boatIndex];
    if (!slot || !boat) return Promise.resolve();
    return api
      .boatSeats(slot.id, boat.boat_id)
      .then((data) => {
        const seatMap = data || {};
        const seats = seatMap.seats || [];
        let seatIndex = -1;
        var etS2 = this.editTask();
        if (etS2 && etS2.seat_no) {
          var si = seats.findIndex((x) => x.seat_no === etS2.seat_no);
          if (si >= 0) { seatIndex = si; }
        }
        // 待生效教练位（本轮刚选、尚未落库）：本地标记占用，避免成员选到教练座
        var pending = this._pendingCoachSeat;
        if (pending && pending !== 'follow') {
          var pno = Number(pending);
          seats.forEach(function (x) {
            if (x.seat_no === pno) { x.occupied = true; x.occupant = '教练位'; }
          });
          if (seatIndex >= 0 && seats[seatIndex] && seats[seatIndex].seat_no === pno) {
            seatIndex = -1;
          }
        }
        this.setData({
          seatMap,
          seats,
          seatIndex,
          boatNature: seatMap.nature,
          isMeCaptain: !!seatMap.is_me_captain,
          coachLocked: seatMap.nature === 'private',
          // 私教课用艇：形式默认锁定为私教课
          typeIndex: seatMap.nature === 'private' ? 1 : this.data.typeIndex,
        });
      })
      .catch(() => {});
  },

  // 教练位号选项：本艇空座（除我选的座）+ 跟船
  buildPositions() {
    // 全部座位可见：已占的置灰不可选；空座在前、跟船垫底；默认第一个空座
    var opts = [];
    var seats = this.data.seats;
    for (var i = 0; i < seats.length; i++) {
      opts.push({
        key: String(seats[i].seat_no),
        label: '#' + seats[i].seat_no,
        disabled: !!seats[i].occupied,
        occupant: seats[i].occupant || ''
      });
    }
    opts.push({ key: 'follow', label: '跟船（教练乘保障船，不占座位）' });
    var posIndex = -1;
    for (var k = 0; k < opts.length; k++) {
      if (!opts[k].disabled) { posIndex = k; break; }
    }
    // 编辑模式回填原教练位号
    var et = this.editTask();
    if (et && et.coach_position) {
      for (var j = 0; j < opts.length; j++) {
        if (opts[j].key === String(et.coach_position)) { posIndex = j; break; }
      }
    }
    this.setData({ positions: opts, positionIndex: posIndex });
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
            (c) => c.available !== false && !c.already_booked
          );
          if (idx >= 0) coachIndex = idx;
        }
        // 私教艇：锁定绑定教练。绑定教练可能不在「可约教练」列表里
        // （按在场状态过滤），缺了就前端补一条并自动选中
        if (this.data.coachLocked && this.data.seatMap.coach_id) {
          var locked = coaches.findIndex((c) => c.id === this.data.seatMap.coach_id);
          if (locked < 0) {
            var cname = '教练';
            var sts = this.data.seatMap.seats || [];
            for (var i = 0; i < sts.length; i++) {
              if (sts[i].occupant && sts[i].occupant.indexOf('教练：') === 0) {
                cname = sts[i].occupant.slice(3);
                break;
              }
            }
            coaches.push({
              id: this.data.seatMap.coach_id,
              name: cname,
              subtitle: '本艇已绑定教练'
            });
            locked = coaches.length - 1;
          }
          coachIndex = locked;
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
        // 编辑模式：选中预约的艇型后链到艇号回填
        var etC = this.editTask();
        if (etC && etC.boat_type_id && boatTypeIndex >= 0) {
          this.fetchBoats();
        }
      })
      .catch(() => {});
  },

  currentSlot() {
    const { slots, slotIndex } = this.data;
    return slotIndex >= 0 ? slots[slotIndex] : null;
  },

  openMenu() {
    this.setData({ menuShow: true });
  },

  closeMenu() {
    this.setData({ menuShow: false });
  },

  goDaily() {
    this.setData({ menuShow: false });
    wx.navigateTo({ url: '/pages/coach/daily/index' });
  },

  noop() {},

  next() {
    const { step, slotIndex, typeIndex, coachIndex, boatTypeIndex, boatIndex, seatIndex, positionIndex } = this.data;
    if (step === 0) {
      if (slotIndex < 0) {
        wx.showToast({ title: '请选择时段', icon: 'none' });
        return;
      }
      this.refreshBoatTypes();
      this.setData({ step: 1 });
      return;
    }
    if (step === 1) {
      if (boatTypeIndex < 0) {
        wx.showToast({ title: '请选择艇型', icon: 'none' });
        return;
      }
      // 数据到位后再切步骤，避免新页面先用旧数据渲染闪一帧
      this.fetchBoats()
        .then(() => this.setData({ step: 2 }))
        .catch(() => this.setData({ step: 2 }));
      return;
    }
    if (step === 2) {
      if (boatIndex < 0) {
        wx.showToast({ title: '请选择艇号', icon: 'none' });
        return;
      }
      // 拉到艇属性后动态裁剪步骤：已认领的艇形式随艇长，跳过「选择形式」
      this.fetchSeatMap()
        .then(() => {
          var nature = this.data.boatNature;
          var kindIdx = this.data.typeIndex;
          var steps2 = this.data.steps;
          if (nature === 'private') {
            kindIdx = 1;
            steps2 = JOIN_PRIVATE_STEPS;
          } else if (nature === 'free') {
            kindIdx = 0;
            steps2 = JOIN_FREE_STEPS;
          } else {
            steps2 = kindIdx === 1 ? PRIVATE_STEPS : FREE_STEPS;
          }
          this.setData({ step: 3, typeIndex: kindIdx, steps: steps2 });
          // 裁剪后的流程含教练步骤时，补拉教练列表（原由形式步骤触发）
          if (steps2.indexOf('选择教练') >= 0) { this.fetchCoaches(); }
        })
        .catch(() => this.setData({ step: 3 }));
      return;
    }
    // step 3 起按步骤名驱动（不同流程步骤数不同）
    var stepName = this.data.steps[step];
    if (stepName === '选择形式') {
      const type = this.data.types[typeIndex];
      if (!type) {
        wx.showToast({ title: '请选择训练形式', icon: 'none' });
        return;
      }
      if (type.key === 'private') {
        this.fetchCoaches();
        this.setData({ step: step + 1 });
      } else {
        this.fetchSeatMap()
          .then(() => this.setData({ step: step + 1 }))
          .catch(() => this.setData({ step: step + 1 }));
      }
      return;
    }
    if (stepName === '选择教练') {
      if (coachIndex < 0) {
        wx.showToast({ title: '请选择教练', icon: 'none' });
        return;
      }
      this.buildPositions();
      this.setData({ step: step + 1 });
      return;
    }
    if (stepName === '教练位号') {
      if (positionIndex < 0) {
        wx.showToast({ title: '请选择教练位号', icon: 'none' });
        return;
      }
      // 座位步骤：重新拉座位图，并把已选教练位号标记为占用
      this._pendingCoachSeat = this.data.positions[positionIndex].key;
      this.fetchSeatMap()
        .then(() => this.setData({ step: step + 1 }))
        .catch(() => this.setData({ step: step + 1 }));
      return;
    }
  },

  prev() {
    const { step } = this.data;
    this.setData({ step: Math.max(0, step - 1) });
  },

  /** 第一步：点「确认预约」→ 弹出详情确认层（此时尚未落库） */
  submit() {
    const slot = this.currentSlot();
    const type = this.data.types[this.data.typeIndex];
    const boatType = this.data.boatTypes[this.data.boatTypeIndex];
    const boat = this.data.boats[this.data.boatIndex];
    const seat = this.data.seats[this.data.seatIndex];
    const coach = this.data.coachIndex >= 0 ? this.data.coaches[this.data.coachIndex] : null;
    const position = this.data.positions[this.data.positionIndex];
    const isPrivate = type && type.key === 'private';
    if (!slot || !type || !boatType || !boat || !seat) {
      wx.showToast({ title: '请先完成选择', icon: 'none' });
      return;
    }
    if (isPrivate && this.data.steps.length > 5 && (!coach || !position)) {
      wx.showToast({ title: '请完成教练与位号选择', icon: 'none' });
      return;
    }

    const payload = {
      time_slot_id: slot.id,
      boat_type_id: boatType.id,
      boat_id: boat.boat_id,
      seat_no: seat.seat_no,
      kind: type.key
    };
    if (isPrivate) {
      payload.coach_id = coach ? coach.id : this.data.seatMap.coach_id;
      if (this.data.boatNature === 'private') {
        // 加入已有私教组：教练位是组的既定属性，不随加入者选择
        payload.coach_position = this.data.seatMap.coach_position || 'follow';
      } else {
        payload.coach_position = position ? position.key : 'follow';
      }
    }

    // 星期由日期算出，用于确认层的大字展示
    const week = '日一二三四五六'[new Date(`${slot.date}T00:00:00`).getDay()];
    var rows2 = [
      { label: '艇号·座位', value: `${boat.code} · #${seat.seat_no}` },
      { label: '形式', value: type.label }
    ];
if (isPrivate && coach) { rows2.push({ label: '教练', value: coach.name }); }
    rows2.push({ label: '艇型', value: `${boatType.name}（${boatType.code}）` });
    const detail = {
      dateText: `${slot.date} 周${week}`,
      timeText: `${slot.start_text} - ${slot.end_text}`,
      rows: rows2
    };

    // 取消截止提示：按训练形式取对应策略文案
    var cancelText =
      isPrivate ? slot.cancel_before_private : slot.cancel_before_free;
    // 转化提示：自由艇艇长改私教，同艇成员将统一转私教
    if (isPrivate && this.data.boatNature === 'free' && this.data.isMeCaptain) {
      cancelText = '确认后本艇转为私教课用艇，同艇成员将一并转为私教课。' + cancelText;
    }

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
          if (e && e.message && e.message.indexOf('该座位刚被预约') >= 0) {
            this.fetchSeatMap();
            this.setData({ step: 3, confirmShow: false });
          }
          wx.showToast({ title: (e && e.message) || '修改失败', icon: 'none' });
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
        this.setData({ submitting: false });
        if (e && e.message && e.message.indexOf('该座位刚被预约') >= 0) {
          this.fetchSeatMap();
          this.setData({ step: 3, confirmShow: false });
          wx.showToast({ title: e.message, icon: 'none' });
          return;
        }
        this.setData({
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
