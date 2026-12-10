const api = require('../../utils/api.js');
const seatLabel = require('../../utils/seat.js').seatLabel;

// 默认值：类型默认自由训练，艇型默认单人双桨，私教默认教练张野
const FREE_STEPS = ['选择时段', '选择艇型', '选择艇号', '训练形式', '选择位置'];
const PRIVATE_STEPS = ['选择时段', '选择艇型', '选择艇号', '训练形式', '选择教练', '选择位置'];
// 加入已被认领的艇：形式/教练/教练位随艇长已定，跳过形式与教练位号步骤
const JOIN_FREE_STEPS = ['选择时段', '选择艇型', '选择艇号', '训练形式', '选择位置'];
const JOIN_PRIVATE_STEPS = ['选择时段', '选择艇型', '选择艇号', '训练形式', '选择教练', '选择位置'];
const DEFAULT_BOAT_TYPE_CODE = '1x';
const DEFAULT_COACH_NAME = '张野';

Page({
  data: {
    conflictShow: false,
    conflictText: '',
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
    seatLocked: false,
    seatMap: {},
    positions: [],
    positionIndex: -1,
    boatNature: null,
    isMeCaptain: false,
    coachLocked: false,
    requireConfirm: false,
    submitting: false,
    editBookingId: null,   // 非空 = 编辑模式
    editKind: '',          // 被编辑预约的训练形式（形式步骤置灰判定用）
    meName: '',            // 我的昵称（座位图名字牌）
    statusBarH: 20,        // 状态栏高度（自定义导航用）
    navOffset: 64,         // 自定义导航总高
    drag: { show: false, x: 0, y: 0, name: '' },
    // 确认预约弹层
    confirmShow: false,
    confirmDetail: [],
    confirmTip: '',
    pendingPayload: null,
    // 错误弹窗
    errorShow: false,
    errorMsg: '',
    // 流程提示弹窗（家族样式）：替代 toast，关闭不打断当前步骤
    hintShow: false,
    hintMsg: '',
    // 预约成功弹窗
    okShow: false,
    okMsg: '',
    // 同场伙伴弹窗（选择时段时预览）
  },

  onLoad() {
    var win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
    var statusBarH = win.statusBarHeight || 20;
    this.setData({
      statusBarH: statusBarH,
      navOffset: statusBarH + 44   // 自定义导航总高（状态栏 + 44px 栏体）
    });
    var me = getApp().globalData.member;
    if (me) { this.setData({ meName: me.nickname || me.name || '' }); }
    this.buildDates();
    // 携带编辑任务或课表预选进入时，由 enterEditMode/applyPrefill
    // 按目标日期拉取，避免两次并发拉取竞态
    if (!getApp().globalData.bookingEdit && !getApp().globalData.bookingPrefill) {
      this.fetchDateAvailability();
    }
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 2 });
      this.getTabBar().refreshBadge();
    }
    // 我的约课「修改预约」跳转而来：进入编辑模式（回填预约内容）
    var editTask = getApp().globalData.bookingEdit;
    if (editTask) {
      getApp().globalData.bookingEdit = null;
      this.enterEditMode(editTask);
      return;
    }
    // 课表弹窗「去约课」带入：按选中艇分组预选时段/艇型/艇号/形式
    var prefill = getApp().globalData.bookingPrefill;
    if (prefill) {
      getApp().globalData.bookingPrefill = null;
      this.applyPrefill(prefill);
      return;
    }
    // 编辑模式保持不变（退出仅在修改成功后），避免 onShow 二次触发误清编辑任务
    // 从其他页（我的约课取消、后台改动等）切回时刷新时段的冲突与余量状态
    if (!this._editMode && this._slotsInited) {
      if (this._needResync) {
        // 修改会话被打断过：日期选择已被重置，完整重建日期与时段
        this._needResync = false;
        this.fetchDateAvailability();
      } else {
        this.fetchSlots(true);   // 静默刷新：保留当前选中，避免 tab 切换闪帧
      }
    }
  },

  // 离开约课页（切 tab / 跳转其他页面）即退出编辑模式：
  // 回到本页时 onShow 走普通模式刷新，恢复常规约课状态
  onHide() {
    if (this._editMode) {
      this.exitEditMode();
      this._needResync = true;   // 修改会话被打断：日期/时段需完整重同步
    }
  },

  /** 编辑模式：回填日期/时段/形式/教练/艇型，提交走 modify 接口 */
  enterEditMode(task) {
    this._editMode = true;
    this._editTask = task;
    this._pendingCoachSeat = null;
    this._coachIsSelf = false;
    const steps = task.kind === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({
      editBookingId: task.id,
      editKind: task.kind || '',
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
    this.setData({ editBookingId: null, editKind: '', okShow: false, step: 0, slotIndex: -1, typeIndex: 0, coachIndex: -1, boatTypeIndex: -1, dateIndex: 0 });
    this.buildDates();
  },

  /** 课表带入预选（非编辑模式）：日期/时段/艇型/艇号/形式按带入信息默认选择 */
  applyPrefill(p) {
    this._editMode = false;
    this._editTask = null;
    this._prefill = p;
    this._pendingCoachSeat = null;
    this._coachIsSelf = false;
    const steps = p.nature === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({
      editBookingId: null,
      editKind: '',
      step: 0,
      slotIndex: -1,
      boatTypeIndex: -1,
      boatIndex: -1,
      seatIndex: -1,
      positionIndex: -1,
      coachIndex: -1,
      typeIndex: p.nature === 'private' ? 1 : 0,
      steps
    });
    this.buildDates(p.date);
    // 按带入日期拉时段，后续链路（fetchSlots/refreshBoatTypes/fetchBoats）逐级回填
    this.fetchDateAvailability();
  },

  /** 当前编辑任务：非编辑模式返回 null（回调里安全判空） */
  editTask() {
    return this._editMode ? this._editTask : null;
  },

  /** 约课流程是否进行中（非编辑模式且已越过第一步）：切 tab 时据此决定是否清空 */
  bookingFlowActive() {
    return !this._editMode && this.data.step > 0;
  },

  /** 中断本次约课：回到第一步并清空已选（切 tab 离开时调用） */
  resetBookingFlow() {
    // 流程序号 +1：发起中的提交请求回来时发现序号变了，就知道流程已被清空
    this._flowSeq = (this._flowSeq || 0) + 1;
    this._prefill = null;
    this._pendingCoachSeat = null;
    this._coachIsSelf = false;
    this.setData({
      step: 0,
      slotIndex: -1,
      boatTypeIndex: -1,
      boatIndex: -1,
      seatIndex: -1,
      positionIndex: -1,
      coachIndex: -1,
      typeIndex: 0,
      steps: FREE_STEPS,
      seats: [],
      seatMap: {},
      boatNature: null,
      isMeCaptain: false,
      coachLocked: false,
      seatLocked: false,
      confirmShow: false,
      pendingPayload: null
    });
    this.fetchSlots();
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
        var pfD = this._prefill;
        if (!etD && pfD && pfD.date) {
          var wantP = openDays.findIndex((d) => d.value === pfD.date);
          if (wantP >= 0) { dateIdx = wantP; }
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

  fetchSlots(preserve) {
    const date = this.data.dates[this.data.dateIndex];
    if (!date) return;                       // 全部日期不可约时不拉取
    // 编辑模式：冲突检查带上随迁成员（他们的已约时段也要置灰）
    var editIds = null;
    var etS0 = this.editTask();
    if (etS0) {
      editIds = [etS0.id].concat(etS0.memberBookingIds || []);
    }
    api
      .slots(date.value, editIds)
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
          // 课表带入：按带入时段默认选中；该时段已有自己的预约时
          // 弹窗提示不可预约，退回默认选择
          var pfS = this._prefill;
          if (pfS && pfS.time_slot_id) {
            var conflictHit = false;
            slots.forEach((s) => {
              if (s.id === pfS.time_slot_id && s.conflict) { conflictHit = true; }
            });
            if (conflictHit) {
              this._prefill = null;   // 用完即清，不影响后续手动选择
              var firstFree = slots.findIndex((s) => !s.conflict);
              this.setData({
                slots,
                slotIndex: slots.length ? (firstFree >= 0 ? firstFree : -1) : -1,
                conflictShow: true,
                conflictText: '该时段已有您的预约，不可重复预约；可在「我的约课」中查看或先取消后再改约'
              });
              return;
            }
            var atP = slots.findIndex((s) => s.id === pfS.time_slot_id);
            if (atP >= 0) {
              this.setData({ slots, slotIndex: atP });
              // 艇型不在此时拉取：点时段前进时 selectSlot 先拉艇型再切步，
              // 预选艇型在那时由预选分支重新勾上
              return;
            }
          }
          // 静默刷新：保留当前选中（时段仍存在且无冲突），避免 tab 切换闪帧
          var keep = -1;
          if (preserve && this.data.slotIndex >= 0 && this.data.slots[this.data.slotIndex]) {
            var prevId = this.data.slots[this.data.slotIndex].id;
            keep = slots.findIndex((s) => s.id === prevId && !s.conflict);
          }
          if (keep >= 0) {
            this.setData({ slots, slotIndex: keep });
          } else {
            // 默认选中第一个无冲突的时段
            const firstFree = slots.findIndex((s) => !s.conflict);
            this.setData({ slots, slotIndex: slots.length ? (firstFree >= 0 ? firstFree : -1) : -1 });
          }
        }
        // 艇型余量只在用到它的步骤（≥1）静默刷新；第一步不拉，
        // 点时段前进时 selectSlot 会先拉艇型再切步（避免无效请求）
        if (this.data.step > 0) { this.refreshBoatTypes(); }
      })
      .catch(() => {
        // 刷新失败时不静默保留旧快照（例如取消预约后旧 conflict 残留会误导）
        this.showHint('时段数据刷新失败，请重试');
      });
  },

  selectSlot(index) {
    // 课表预选保留到用户主动偏离：换到非预选时段才失效；
    // 重选预选时段（确认前进）时保留，艇型/艇号预选在刷新链里重新套用
    var pf = this._prefill;
    if (pf && pf.time_slot_id && this.data.slots[index] &&
        this.data.slots[index].id !== pf.time_slot_id) {
      this._prefill = null;
    }
    this.setData({ slotIndex: index, boatTypeIndex: -1 });
    // 选定时段后直接进入下一步（艇型）；数据到位再切步，避免旧列表闪一帧
    var pT = this.refreshBoatTypes();
    if (pT && pT.then) {
      pT.then(() => this.setData({ step: 1 })).catch(() => this.setData({ step: 1 }));
    } else {
      this.setData({ step: 1 });
    }
  },


  noop() {},

  onSlotChange(e) {
    const index = Number(e.currentTarget.dataset.index);
    const slot = this.data.slots[index];
    if (!slot) return;
    // 冲突时段（已有自己的预约）不可选：家族弹窗提示
    if (slot.conflict) {
      this.setData({
        conflictShow: true,
        conflictText: '该时段已有您的预约，可在「我的约课」中查看或先取消后再改约'
      });
      return;
    }
    this.selectSlot(index);
  },

  closeConflict() {
    this.setData({ conflictShow: false });
  },



  onKindChange(e) {
    const index = Number(e.currentTarget.dataset.index);
    const type = this.data.types[index];
    // 私教课用艇：形式锁定为私教课——点私教课保持选中并前进，点自由训练提示不可改
    if (this.data.boatNature === 'private') {
      if (type.key === 'free') {
        this.showHint('本艇是私教课用艇，形式为私教课，不可更改');
        return;
      }
      this.setData({ typeIndex: index });
      this.next();
      return;
    }
    // 修改预约不改变训练形式：点选非当前形式时拦截（当前形式保持选中）
    if (this._editMode && type.key !== (this.data.editKind || type.key)) {
      this.showHint('修改预约不改变训练形式，请重新预约。');
      return;
    }
    // 自由艇转私教仅艇长可发起
    if (type.key === 'private' && this.data.boatNature === 'free' && !this.data.isMeCaptain) {
      this.showHint('转私教课需由艇长操作');
      return;
    }
    const steps = type.key === 'private' ? PRIVATE_STEPS : FREE_STEPS;
    this.setData({ typeIndex: index, coachIndex: -1, positionIndex: -1, steps });
    this.next();   // 选定形式后直接进入下一步（我的位置）
  },

  onCoachTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.coaches[index];
    if (this.data.coachLocked) {
      // 绑定教练已自动选中：点本人静默通过，点其他教练才提示不可改
      if (index !== this.data.coachIndex) {
        this.showHint('本艇已绑定教练');
      }
      return;
    }
    if (item && item.available === false) {
      this.showHint(item.subtitle || '该教练该时段不可选');
      return;
    }
    this._pendingCoachSeat = 'follow';   // 教练位默认跟船，可在我的位置拖拽调整
    this._coachIsSelf = false;
    this.setData({ coachIndex: index });
  },

  /** 教练名字：优先本轮选择的教练，其次组内绑定教练 */
  _coachDisplayName(seatMap) {
    if (this.data.coachIndex >= 0 && this.data.coaches[this.data.coachIndex]) {
      return this.data.coaches[this.data.coachIndex].name || '教练';
    }
    if (seatMap && seatMap.coach_id) {
      for (var i = 0; i < this.data.coaches.length; i++) {
        if (this.data.coaches[i].id === seatMap.coach_id) {
          return this.data.coaches[i].name || '教练';
        }
      }
      return '教练';
    }
    return '';
  },

  onBoatTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.boatTypes[index];
    if (item._locked) {
      this.showHint('您是该时段所带艇的教练，只能预约该艇');
      return;
    }
    if (item.sold_out) {
      this.showHint('该艇型已约满');
      return;
    }
    this._pendingCoachSeat = null;
    this._coachIsSelf = false;
    // 课表预选：手选其他艇型即失效；仍选预选艇型则保留（艇号预选在 fetchBoats 重套用）
    var pfT = this._prefill;
    if (pfT && pfT.boat_type_code && item.code !== pfT.boat_type_code) {
      this._prefill = null;
    }
    this.setData({ boatTypeIndex: index, boatIndex: -1, seats: [], seatIndex: -1, seatMap: {}, boatNature: null, isMeCaptain: false, seatLocked: false });
    // 选定艇型后直接进入下一步（艇号），无需点「下一步」
    this.fetchBoats()
      .then(() => this.setData({ step: 2 }))
      .catch(() => this.setData({ step: 2 }));
  },

  // 艇号选择（step 2）
  onShipTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.boats[index];
    if (!item) return;
    if (item._locked) {
      this.showHint('您是该时段所带艇的教练，只能预约该艇');
      return;
    }
    // 编辑模式下自己所在的艇即使余 0 座也可选（自己的座位仍留给自己）
    if (item.remaining_seats === 0 && !item._own) {
      this.showHint('该艇已满');
      return;
    }
    // 编辑模式：空位少于迁移人数的艇不可选（提交会被整组容纳性校验拒绝）
    if (item._small) {
      this.showHint('该艇空位不足，无法容纳全组，请选择其他艇');
      return;
    }
    this._pendingCoachSeat = null;
    this._coachIsSelf = false;
    // 课表预选：手选其他艇号即失效
    var pfB2 = this._prefill;
    if (pfB2 && pfB2.boat_code && item.code !== pfB2.boat_code) {
      this._prefill = null;
    }
    this.setData({ boatIndex: index, seatIndex: -1, seats: [], seatMap: {}, seatLocked: false });
    // 选定艇号后直接进入下一步（形式/座位），无需点「下一步」
    this.next();
  },

  // 座位选择（step 3）：只能点空座
  // ── 拖拽排座：按住名字拖到目标座位行 ──
  onSeatDragStart(e) {
    this._lastHint = null;
    var idx = Number(e.currentTarget.dataset.index);
    var row = this.data.seats[idx];
    if (!row) return;
    var et = this.editTask();
    var isMe = idx === this.data.seatIndex;
    var canArrange = !!(et && et.captain);
    // 可拖：自己的名字（未锁）；艇长编辑时可拖随迁成员名字牌；
    // 教练名字牌（coachDraggable，在 F 与空座间拖拽分配教练位）
    var draggable =
      (!this.data.seatLocked && isMe) ||
      (canArrange && row.ghost) ||
      (row.coachChip && this.data.coachDraggable);
    if (!draggable) return;
    var t = e.touches[0];
    this._drag = {
      from: idx,
      isMe: isMe,
      who: row.coachChip ? 'coach' : 'member',
      bookingId: isMe ? (et ? et.id : null) : row.booking_id,
      name: isMe ? (this.data.meName || '我') : row.occupant
    };
    // 整行抬起跟随手指：几何取自该行实际位置；原行置灰示意
    var rect = (this._seatRects || [])[idx] || null;
    var geo = rect ? { left: rect.left, width: rect.width } : { left: 12, width: 351 };
    this.setData({
      drag: {
        show: true,
        y: t.clientY,
        left: geo.left,
        width: geo.width,
        label: row.label,
        name: this._drag.name,
        me: this._drag.isMe
      },
      ['seats[' + idx + '].dragging']: true
    });
    var self = this;
    wx.createSelectorQuery().selectAll('.seat-slot').boundingClientRect(function (rs) {
      self._seatRects = rs || [];
      // 首次拖拽 rects 异步到达后校正浮层行的水平位置与宽度
      if (self._drag && rs && rs[idx]) {
        self.setData({ 'drag.left': rs[idx].left, 'drag.width': rs[idx].width });
      }
    }).exec();
  },

  onSeatDragMove(e) {
    if (!this._drag) return;
    // 整行只随手指纵向移动，水平位置固定（iOS 列表重排手感）
    this.setData({ 'drag.y': e.touches[0].clientY });
  },

  onSeatDragEnd(e) {
    var d = this._drag;
    this._drag = null;
    var hint = this._hitSeatIndex(e.changedTouches[0].clientY);
    var seats = this.data.seats;
    this._lastHint = null;
    if (d) { seats[d.from].dragging = false; }   // 归位：解除抬起置灰
    var patch = { seats: seats, drag: { show: false, y: 0 } };
    if (!d || hint == null || hint === d.from) { this.setData(patch); return; }
    var from = seats[d.from];
    var to = seats[hint];
    var et = this.editTask();
    var canArrange = !!(et && et.captain);

    if (d.who === 'coach') {
      // 教练名字牌：跟船位=跟船；空座=占该座；本组成员座位=互换
      //（教练占其数字座位，成员挪到教练原位置）；非本组成员占用座位=拒绝
      if (to.isFollow) {
        from.coachChip = false; from.occupied = false; from.occupant = '';
        to.occupied = true; to.occupant = d.name; to.coachChip = true;
        this._pendingCoachSeat = 'follow';
        this.setData({ seats: seats, drag: { show: false, x: 0, y: 0, name: '' } });
        return;
      }
      var wasMySeat = hint === this.data.seatIndex;
      var isGroupSeat = wasMySeat || to.ghost;
      if (to.occupied && !to.ghost && !to.coachChip && !wasMySeat) {
        this.setData(patch); return;   // 非本组成员的占用座位
      }
      // 被挤成员的去处：教练来自数字座位 → 成员接教练原座位；
      // 教练来自 F → 成员顺延到第一个空数字座位（无空位则拒绝）
      var displaced = null;
      if (!from.isFollow) {
        displaced = d.from;
      } else if (isGroupSeat) {
        for (var d1 = 0; d1 < seats.length; d1++) {
          var rr3 = seats[d1];
          if (rr3.isFollow || d1 === hint) { continue; }
          if (!rr3.occupied && !rr3.ghost) { displaced = d1; break; }
        }
        if (displaced === null) {
          this.showHint('船上没有空位了，教练只能跟船');
          this.setData(patch);
          return;
        }
      }
      from.coachChip = false; from.occupied = false; from.occupant = ''; from.ghost = false;
      if (displaced !== null) {
        var moved = seats[displaced];
        // 我的座位靠选中态展示（occupied=false）；成员名字牌靠 occupied 渲染，
        // 挤占后必须保持 true，否则成员名字会"消失"
        moved.occupied = !wasMySeat;
        moved.occupant = wasMySeat ? (this.data.meName || '我') : to.occupant;
        moved.booking_id = wasMySeat ? (et ? et.id : null) : to.booking_id;
        moved.ghost = !wasMySeat;
      }
      to.occupied = true; to.occupant = d.name; to.coachChip = true; to.ghost = false;
      this._pendingCoachSeat = String(to.seat_no);
      var finish = { seats: seats, drag: { show: false, x: 0, y: 0, name: '' } };
      if (wasMySeat && displaced !== null) { finish.seatIndex = displaced; }
      this.setData(finish);
      return;
    }
    if (d.isMe) {
      // 自己的名字：拖到空位=移动；拖到成员/教练名字牌=互换
      if (to.isFollow) { this.setData(patch); return; }
      if (to.coachChip && !to.isFollow) {
        // 与教练互换：我占其数字座位，教练挪到我的原座位
        var coachOcc = to.occupant;
        to.occupant = d.name; to.booking_id = et ? et.id : null;
        to.ghost = false; to.coachChip = false; to.occupied = false;
        this._pendingCoachSeat = String(to.seat_no);
        from.occupied = true; from.occupant = coachOcc;
        from.coachChip = true; from.ghost = false; from.booking_id = null;
        this.setData({ seats: seats, seatIndex: hint, drag: { show: false, x: 0, y: 0, name: '' } });
        return;
      }
      if (to.occupied && !to.ghost) { this.setData(patch); return; }   // 非本组成员占用=拒绝
      if (to.ghost) {
        // 挤占顺延：我占该成员座位；被挤成员优先坐到我腾出的原座位
        //（最可预期、就在视线处），原座位不可用时顺延到第一个空位
        from.occupied = false; from.occupant = ''; from.booking_id = null; from.ghost = false;
        var free2 = d.from;
        if (seats[free2] && (seats[free2].occupied || seats[free2].ghost)) {
          free2 = -1;
          for (var f2 = 0; f2 < seats.length; f2++) {
            var r2 = seats[f2];
            if (r2.isFollow || f2 === hint || f2 === this.data.seatIndex) { continue; }
            if (!r2.occupied && !r2.ghost) { free2 = f2; break; }
          }
        }
        if (free2 < 0) {
          from.occupied = true; from.occupant = d.name;
          from.booking_id = et ? et.id : null; from.ghost = false;
          this.showHint('船上没有空位了，无法挤占');
          this.setData(patch);
          return;
        }
        var mv2 = seats[free2];
        mv2.occupied = true; mv2.occupant = to.occupant;
        mv2.booking_id = to.booking_id; mv2.ghost = true;
        to.occupied = false; to.occupant = d.name;
        to.booking_id = et ? et.id : null; to.ghost = false;
        this.setData({ seats: seats, seatIndex: hint, drag: { show: false, x: 0, y: 0, name: '' } });
        return;
      }
      if (!to.occupied && !to.ghost) {
        from.occupied = false; from.occupant = ''; from.booking_id = null; from.ghost = false;
        to.occupied = false; to.occupant = d.name; to.booking_id = et ? et.id : null; to.ghost = false;
        this.setData({ seats: seats, seatIndex: hint, drag: { show: false, x: 0, y: 0, name: '' } });
        return;
      }
      // 与成员互换
      from.occupied = true; from.occupant = to.occupant;
      from.booking_id = to.booking_id; from.ghost = true;
      to.occupied = false; to.occupant = d.name;
      to.booking_id = et ? et.id : null; to.ghost = false;
      this.setData({ seats: seats, seatIndex: hint, drag: { show: false, x: 0, y: 0, name: '' } });
      return;
    }
    if (!canArrange || !from.ghost) { this.setData(patch); return; }
    if (to.isFollow) { this.setData(patch); return; }   // 跟船位仅教练可占
    // 艇长拖随迁成员：我的座位=对调（优先判断——我的行未标记 occupied，
    // 否则会被「空位」分支误处理导致名字消失）；空位=移动；其他成员=对调
    if (hint === this.data.seatIndex) {
      from.occupant = this.data.meName; from.booking_id = et ? et.id : null;
      from.ghost = false; from.occupied = false;
      to.occupant = d.name; to.booking_id = d.bookingId; to.ghost = true; to.occupied = true;
      this.setData({ seats: seats, seatIndex: d.from, drag: { show: false, x: 0, y: 0, name: '' } });
      return;
    }
    if (!to.occupied && !to.ghost) {
      from.occupied = false; from.occupant = ''; from.booking_id = null; from.ghost = false;
      to.occupied = true; to.occupant = d.name; to.booking_id = d.bookingId; to.ghost = true;
      this.setData({ seats: seats, drag: { show: false, x: 0, y: 0, name: '' } });
      return;
    }
    if (to.ghost) {
      // 挤占顺延：拖入者占目标座位，被挤成员顺延到第一个空位
      //（拖出者原座位腾空，可作顺延去处；无空位则保持原状并提示）
      from.occupied = false; from.occupant = ''; from.booking_id = null; from.ghost = false;
      var free = -1;
      for (var f = 0; f < seats.length; f++) {
        var rr = seats[f];
        // 选中座位渲染恒为己名：写入别人名字会视觉消失并污染数据
        if (rr.isFollow || f === hint || f === this.data.seatIndex) { continue; }
        if (!rr.occupied && !rr.ghost) { free = f; break; }
      }
      if (free < 0) {
        from.occupied = true; from.occupant = d.name;
        from.booking_id = d.bookingId; from.ghost = true;
        this.showHint('船上没有空位了，无法挤占');
        this.setData(patch);
        return;
      }
      var moved = seats[free];
      moved.occupied = true; moved.occupant = to.occupant;
      moved.booking_id = to.booking_id; moved.ghost = true;
      to.occupied = true; to.occupant = d.name; to.booking_id = d.bookingId; to.ghost = true;
      this.setData({ seats: seats, drag: { show: false, x: 0, y: 0, name: '' } });
      return;
    }
    if (to.coachChip && !to.isFollow) {
      // 拖到教练所在数字座位：与教练互换（教练挪到成员原座位）
      var coachOcc2 = to.occupant;
      to.occupant = d.name; to.booking_id = d.bookingId;
      to.ghost = true; to.coachChip = false;
      this._pendingCoachSeat = String(from.seat_no);
      from.occupant = coachOcc2; from.coachChip = true;
      from.occupied = true; from.ghost = false;
      this.setData({ seats: seats, drag: { show: false, x: 0, y: 0, name: '' } });
      return;
    }
    this.setData(patch);
  },

  _hitSeatIndex(clientY) {
    var rs = this._seatRects || [];
    for (var i = 0; i < rs.length; i++) {
      if (clientY >= rs[i].top && clientY < rs[i].top + rs[i].height) { return i; }
    }
    return null;
  },

  onSeatTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.seats[index];
    if (this.data.seatLocked) {
      this.showHint('教练兼学员，座位与教练位置一致');
      return;
    }
    // 发起人不随迁：没有「我的位置」，点空位不做任何事（不会把自己放上去）
    var etTap = this.editTask();
    if (etTap && etTap.selfMigrating === false) {
      return;
    }
    if (item && item.ghost) {
      this.showHint('拖动名字牌可调整座位');
      return;
    }
    if (item && item.isFollow) {
      this.showHint('跟船位仅教练可占，拖动教练名字牌可调整教练位');
      return;
    }
    if (!item || item.occupied) {
      this.showHint('该座位已被占用');
      return;
    }
    this.setData({ seatIndex: index });
  },

  // 教练位号选择（step 6）
  onPositionTap(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.positions[index];
    if (item && item.disabled) {
      this.showHint('该座位已被占用');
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
        var pfK = this._prefill;
        // 编辑模式：空位少于迁移人数的艇置灰（2 人迁不了余 1 座的艇）；
        // 原艇豁免（同艇换座不占新座位）
        var crewN = etS && etS.crew ? etS.crew.length : (etS ? 1 : 0);
        if (etS) {
          boats.forEach((b) => {
            b._small = b.remaining_seats < crewN;
          });
          if (etS.boat_id) {
            boats.forEach((b) => {
              if (b.boat_id === etS.boat_id) { b._small = false; }
            });
          }
        }
        // 同上：编辑模式豁免教练绑定锁定
        var bind = this.editTask() ? null : this.currentCoachBinding();
        if (bind) {
          // 只能约自己带的艇：其余置灰
          var bk2 = boats.findIndex((b) => b.boat_id === bind.boat_id);
          boats.forEach((b) => { b._locked = b.boat_id !== bind.boat_id; });
          if (bk2 >= 0) { boatIndex = bk2; }
        } else if (etS && etS.boat_id) {
          var bi = boats.findIndex((b) => b.boat_id === etS.boat_id);
          if (bi >= 0) {
            boats[bi]._own = true;   // 编辑模式：自己所在的艇不按余座置灰（自己的座位留给自己）
            boatIndex = bi;
          } else {
            // 原艇不在该艇型列表（编辑中改了艇型）：默认选第一个有余座的艇
            for (var j = 0; j < boats.length; j++) {
              if (boats[j].remaining_seats > 0 && !boats[j]._small) { boatIndex = j; break; }
            }
          }
        } else if (pfK && pfK.boat_code) {
          // 课表带入：按艇号默认选中（已满则退回默认规则）
          var bk = boats.findIndex((b) => b.code === pfK.boat_code);
          if (bk >= 0 && boats[bk].remaining_seats > 0 && !boats[bk]._small) { boatIndex = bk; }
          // 预选保留：用户手选其他艇号/艇型/时段时才清除（selectSlot/onBoatTap/onShipTap）
        } else if (this.data.boatIndex >= 0 && this.data.boats[this.data.boatIndex]) {
          // 已有选中：按艇号在新列表中保持（next() 重进该步会再次拉取）
          var curBoat = this.data.boats[this.data.boatIndex].code;
          var b2 = boats.findIndex((b) => b.code === curBoat && b.remaining_seats > 0 && !b._small);
          if (b2 >= 0) {
            boatIndex = b2;
          } else {
            for (var j = 0; j < boats.length; j++) {
              if (boats[j].remaining_seats > 0 && !boats[j]._small) { boatIndex = j; break; }
            }
          }
        } else {
          // 默认选中第一个有余座的艇
          for (var i = 0; i < boats.length; i++) {
            if (boats[i].remaining_seats > 0 && !boats[i]._small) { boatIndex = i; break; }
          }
        }
        this.setData({ boats, boatIndex });
        // 座位图不在此时拉取：进入「我的位置」前（next/形式/教练分支）按需拉取
      })
      .catch(() => {});
  },

  // 拉取座位图（step 3 数据），编辑模式回填座位/形式/教练/位号
  fetchSeatMap() {
    const slot = this.currentSlot();
    var boat = this.data.boats[this.data.boatIndex];
    if (!slot) return Promise.resolve();
    if (!boat) {
      // 艇号索引缺失（流程边界残留）：按当前艇型补拉并默认选艇后再取座位图
      var bt = this.data.boatTypes[this.data.boatTypeIndex];
      if (!bt) return Promise.resolve();
      return api.boats(slot.id, bt.id).then((d) => {
        const boats = d.items || [];
        var idx = -1;
        for (var i = 0; i < boats.length; i++) {
          if (boats[i].remaining_seats > 0) { idx = i; break; }
        }
        this.setData({ boats: boats, boatIndex: idx });
        if (idx < 0) return Promise.resolve();
        return this.fetchSeatMap();
      });
    }
    return api
      .boatSeats(slot.id, boat.boat_id)
      .then((data) => {
        const seatMap = data || {};
        const seats = seatMap.seats || [];
        var btCode = (this.data.boatTypes[this.data.boatTypeIndex] || {}).code;
        seats.forEach(function (x) {
          x.label = seatLabel(x.seat_no, btCode);
        });
        // 整组排座预览：编辑模式带勾选成员时（换艇/换时段/原地调整均可），
        // 成员按各自座位号映射到座位图并标记名字牌（可拖拽，随提交落座）；
        // 自己原座位留给预选不占位。
        // 迁移时座位号与目标艇留守成员（或先标记者）冲突：顺延到下一个可用座位
        var etM = this.editTask();
        var crewList = etM && etM.crew ? etM.crew : [];
        if (etM && etM.boat_id && crewList.length) {
          var movedCtx =
            boat.boat_id !== etM.boat_id ||
            (slot && slot.id !== etM.time_slot_id);
          var claimed = {};
          crewList.forEach(function (c) {
            if (c.booking_id === etM.id) { return; }   // 自己的座位留给预选
            if (!movedCtx) {
              // 原地调整：成员在自己当前座位上标记
              seats.forEach(function (t) {
                if (t.seat_no === c.seat_no) {
                  t.occupied = true;
                  t.occupant = c.nickname;
                  t.booking_id = c.booking_id;
                  t.ghost = true;
                }
              });
              return;
            }
            // 迁移：优先原座位号；被占或被先标记者顺延到第一个可用座位
            var preferred = null, fallback = null;
            seats.forEach(function (t) {
              if (claimed[t.seat_no]) { return; }
              if (t.seat_no === c.seat_no && !t.occupied) { preferred = t.seat_no; }
              if (fallback === null && !t.occupied) { fallback = t.seat_no; }
            });
            var seatNo = preferred !== null ? preferred : fallback;
            if (seatNo === null) { return; }   // 座位图已满（_small 前置已拦）
            claimed[seatNo] = true;
            seats.forEach(function (t) {
              if (t.seat_no === seatNo) {
                t.occupied = true;
                t.occupant = c.nickname;
                t.booking_id = c.booking_id;
                t.ghost = true;
              }
            });
          });
        }
        // 私教流程：座位图末尾追加跟船位 F（仅教练可占）
        var isPrivateFlow = (seatMap.nature === 'private') ||
          ((this.data.types[this.data.typeIndex] || {}).key === 'private');
        if (isPrivateFlow) {
          seats.push({
            seat_no: 'F', label: 'F', isFollow: true,
            occupied: false, occupant: '', ghost: false, booking_id: null
          });
        }
        return { seatMap: seatMap, seats: seats };
      })
      .then((m) => {
        const seatMap = m.seatMap;
        const seats = m.seats;
        let seatIndex = -1;
        var etS2 = this.editTask();
        var selfMigrating = !etS2 || etS2.selfMigrating !== false;
        if (etS2 && etS2.seat_no && selfMigrating) {
          var si = seats.findIndex((x) => x.seat_no === etS2.seat_no);
          // 同艇编辑：自己的座位即使显示为占用（占用者是自己）也预选；
          // 换艇时原座位号被他人占用则不预选，走默认（最大可选空座）
          if (
            si >= 0 &&
            (!seats[si].occupied || (boat && etS2.boat_id === boat.boat_id))
          ) {
            seatIndex = si;
            // 同艇编辑：自己的座位不按占用置灰（占用者就是本人）
            if (seats[si].occupied) {
              seats[si].occupied = false;
              seats[si].occupant = '';
            }
          }
        }
        if (seatIndex < 0 && selfMigrating) {
          // 默认选座：从上往下第一个未占用位置（F 为教练跟船位，跳过）
          // 发起人不随迁：不分配「我的位置」
          for (var i = 0; i < seats.length; i++) {
            if (!seats[i].occupied && !seats[i].isFollow) { seatIndex = i; break; }
          }
        }
        // 教练位（在我的位置中拖拽分配）：pending='follow' → F 行显示教练；
        // pending=座位号 → 该座被教练占用（成员不可选）。本地标记，随提交落库
        var pending = this._pendingCoachSeat;
        var etP = this.editTask();
        var pickedCoach = this.data.coachIndex >= 0 ? this.data.coaches[this.data.coachIndex] : null;
        var coachChanged = !!(etP && etP.coach_id && pickedCoach &&
                              pickedCoach.id !== etP.coach_id);
        if (coachChanged && !pending) {
          pending = 'follow';   // 换教练：默认跟船，不继承原教练位号
        }
        if (!pending && !coachChanged && etP &&
            etP.coach_position !== null && etP.coach_position !== undefined) {
          pending = String(etP.coach_position);   // 编辑：原教练位号回填
        }
        if (!pending && seatMap.coach_position) {
          pending = String(seatMap.coach_position);   // 加入已确立私教组：按组属性展示
        }
        var coachName = this._coachDisplayName(seatMap);
        var seatLocked = false;
        if (this._coachIsSelf) {
          // 教练兼学员：教练位=我的座位，锁定
          seatLocked = true;
        } else if (coachName && pending && pending !== 'follow') {
          var pno = Number(pending);
          seats.forEach(function (x) {
            if (x.seat_no === pno) {
              x.occupied = true;
              x.occupant = coachName;
              x.coachChip = true;
            }
          });
          if (!this.editTask()) {
            // 教练占了座位：我的座位默认改为第一个可用座位
            seatIndex = -1;
            for (var k2 = 0; k2 < seats.length; k2++) {
              if (!seats[k2].occupied && !seats[k2].isFollow) { seatIndex = k2; break; }
            }
          } else if (seatIndex >= 0 && seats[seatIndex] && seats[seatIndex].seat_no === pno) {
            // 编辑模式保留原座位；恰好与教练位冲突时清空需手选
            seatIndex = -1;
          }
        }
        // F 行：教练处于跟船位时显示教练名字牌
        if (coachName && (!pending || pending === 'follow')) {
          for (var f1 = 0; f1 < seats.length; f1++) {
            if (seats[f1].isFollow) {
              seats[f1].occupied = true;
              seats[f1].occupant = coachName;
              seats[f1].coachChip = true;
              break;
            }
          }
        }
        // 教练名字牌是否可拖：教练兼学员锁定；加入已确立私教组是组的既定属性；
        // 新预约与艇长编辑可拖；1x 唯一座位留给学员，教练锁定跟船
        var numericSeats = 0;
        for (var n1 = 0; n1 < seats.length; n1++) {
          if (!seats[n1].isFollow) { numericSeats++; }
        }
        var coachDraggable = !!coachName && !seatLocked && numericSeats > 1 &&
          this.data.boatNature !== 'private' && (!etP || etP.captain === true);
        this.setData({
          seatMap,
          seats,
          seatIndex,
          seatLocked: seatLocked,
          boatNature: seatMap.nature,
          isMeCaptain: !!seatMap.is_me_captain,
          // 私教艇锁定教练——仅对非艇长；艇长可整组更换教练
          coachLocked: seatMap.nature === 'private' && !seatMap.is_me_captain,
          coachDraggable: coachDraggable,
          // 私教课用艇：形式默认锁定为私教课
          typeIndex: seatMap.nature === 'private' ? 1 : this.data.typeIndex,
        });
      })
      .catch((e) => {
        console.error('[rowing] boat-seats 加载失败:', e);
        this.showHint('座位数据加载失败：' + ((e && e.message) || '请重试'));
      });
  },


  // 教练位号选项：本艇空座（除我选的座）+ 跟船
  buildPositions() {
    // 1x 私教：唯一座位留给学员，教练只能跟船——两个选项都展示但锁定，默认跟船
    // 覆盖两种状态：加入已认领私教艇（boatNature=private）/ 空艇首约且已选私教课
    var seats0 = this.data.seats;
    var privateNow = this.data.boatNature === 'private' ||
      (!this.data.boatNature && this.data.types[this.data.typeIndex] &&
       this.data.types[this.data.typeIndex].key === 'private');
    if (privateNow && seats0.length === 1) {
      this.setData({
        positions: [
          { key: String(seats0[0].seat_no), label: seatLabel(seats0[0].seat_no, (this.data.boatTypes[this.data.boatTypeIndex] || {}).code), disabled: true, occupant: '' },
          { key: 'follow', label: '跟船（教练乘保障船，不占座位）', disabled: true, occupant: '' }
        ],
        positionIndex: 1
      });
      return;
    }
    // 全部座位可见：已占的置灰不可选；空座在前、跟船垫底；默认第一个空座
    var opts = [];
    var seats = this.data.seats;
    var btCode = (this.data.boatTypes[this.data.boatTypeIndex] || {}).code;
    for (var i = 0; i < seats.length; i++) {
      opts.push({
        key: String(seats[i].seat_no),
        label: seatLabel(seats[i].seat_no, btCode),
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
    const boat = this.data.boats[this.data.boatIndex];
    if (!slot) return Promise.resolve();
    return api
      .coaches(slot.id, boat ? boat.boat_id : null)
      .then((data) => {
        const coaches = data.items || [];
        let coachIndex = -1;
        var etC = this.editTask();
        if (etC && etC.coach_id) {
          // 回填原教练：须在目标时段仍可选（如已带另一条艇则置灰，改默认第一个可用教练）
          var ci = coaches.findIndex((c) => c.id === etC.coach_id);
          if (ci >= 0 && coaches[ci].available !== false) { coachIndex = ci; }
        }
        if (coachIndex < 0) {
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
        // 所选艇已是确立的私教组且自己非艇长：教练步骤即锁定绑定教练
        //（此前要等座位图步骤才设置 coachLocked，灰名教练仍可被点选）
        var b0 = this.data.boats[this.data.boatIndex];
        var joinLocked = !!(b0 && b0.nature === 'private' && !b0.is_me_captain);
        this.setData({ coaches: coaches, coachIndex: coachIndex,
                       coachLocked: joinLocked || this.data.coachLocked });
      })
      .catch(() => {});
  },

  refreshBoatTypes() {
    const slot = this.currentSlot();
    if (!slot) return null;
    return api
      .boatTypes(slot.id)
      .then((data) => {
        // 就地补 sold_out，不用对象展开（真机兼容）
        const items = data.items || [];
        items.forEach((t) => { t.sold_out = t.remaining <= 0; });
        let boatTypeIndex = -1;
        var etB = this.editTask();
        var pfB = this._prefill;
        // 教练绑定锁定仅用于新建预约；编辑已有预约不受此限
        var bind = this.editTask() ? null : this.currentCoachBinding();
        if (bind) {
          // 该时段本人是教练：只能约自己带的艇型，其余置灰
          var bi2 = items.findIndex((t) => t.id === bind.boat_type_id);
          items.forEach((t) => { t._locked = t.id !== bind.boat_type_id; });
          if (bi2 >= 0) { boatTypeIndex = bi2; }
        } else if (etB && etB.boat_type_id) {
          // 是否可迁移只取决于可用座位数与人数：座位数容不下勾选人数的置灰
          var needSeats = etB.crew ? etB.crew.length : 1;
          items.forEach((t) => {
            t._small = !!needSeats && t.seat_count < needSeats;
          });
          var bi = items.findIndex((t) => t.id === etB.boat_type_id);
          if (bi >= 0) { boatTypeIndex = bi; }
        } else if (pfB && pfB.boat_type_code) {
          // 课表带入：按艇型代码默认选中
          var pi = items.findIndex((t) => t.code === pfB.boat_type_code && !t.sold_out);
          if (pi >= 0) { boatTypeIndex = pi; }
        } else if (this.data.boatTypeIndex >= 0 && this.data.boatTypes[this.data.boatTypeIndex]) {
          // 已有选中（课表预选/用户手选）：仅刷新余量数据，不覆盖选中项。
          // next() 进入艇型步骤会再次调用本方法，若无此守卫预选会被默认值冲掉
          var curCode = this.data.boatTypes[this.data.boatTypeIndex].code;
          var ck = items.findIndex((t) => t.code === curCode && !t.sold_out);
          boatTypeIndex = ck >= 0 ? ck : this.data.boatTypeIndex;
        } else {
          const idx = items.findIndex((t) => t.code === DEFAULT_BOAT_TYPE_CODE);
          if (idx >= 0 && !items[idx].sold_out) boatTypeIndex = idx;
        }
        this.setData({ boatTypes: items, boatTypeIndex });
        // 艇号列表不在此时拉取：点艇型前进时 onBoatTap 会先拉再切步，
        // 编辑回填原艇/课表预选艇号在那时由同分支处理
      })
      .catch(() => {});
  },

  currentSlot() {
    const { slots, slotIndex } = this.data;
    return slotIndex >= 0 ? slots[slotIndex] : null;
  },

  /** 一时段一身份：本人是当前时段教练时返回所带艇绑定，否则 null */
  currentCoachBinding() {
    var sl = this.currentSlot();
    return sl && sl.coach_binding ? sl.coach_binding : null;
  },

  noop() {},

  next() {
    const { step, slotIndex, typeIndex, coachIndex, boatTypeIndex, boatIndex, seatIndex, positionIndex } = this.data;
    if (step === 0) {
      if (slotIndex < 0) {
        this.showHint('请选择时段');
        return;
      }
      var pN = this.refreshBoatTypes();
      if (pN && pN.then) {
        pN.then(() => this.setData({ step: 1 })).catch(() => this.setData({ step: 1 }));
      } else {
        this.setData({ step: 1 });
      }
      return;
    }
    if (step === 1) {
      if (boatTypeIndex < 0) {
        this.showHint('请选择艇型');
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
        this.showHint('请选择艇号');
        return;
      }
      // 步骤裁剪与形式锁定用 boats 列表自带组属性（与座位图同源同语义），
      // boat-seats 统一推迟到进入「我的位置」前（形式/教练分支）按需拉取
      var bSel = this.data.boats[boatIndex];
      var natureSel = bSel ? bSel.nature : null;
      var etM = this.editTask();
      var kindIdx = this.data.typeIndex;
      var steps2 = this.data.steps;
      if (!etM && natureSel === 'private') {
        // 加入已认领私教艇：形式/教练随艇长（形式页锁定不可改）
        kindIdx = 1;
        steps2 = JOIN_PRIVATE_STEPS;
      } else if (!etM && natureSel === 'free') {
        kindIdx = 0;
        steps2 = JOIN_FREE_STEPS;
      } else {
        // 编辑模式不裁剪：艇长可改形式/教练/教练位置
        steps2 = kindIdx === 1 ? PRIVATE_STEPS : FREE_STEPS;
      }
      var patch = { typeIndex: kindIdx, steps: steps2, step: 3 };
      if (!etM) {
        // 形式页的锁定/提示依赖组属性：由列表数据直接带出（空艇置空，
        // 同时清掉上一条艇的残留），不再借座位图请求获取
        patch.boatNature = natureSel || null;
        patch.isMeCaptain = !!(bSel && bSel.is_me_captain);
      }
      // 裁剪后的流程含教练步骤时，补拉教练列表（原由形式步骤触发）
      if (steps2.indexOf('选择教练') >= 0) { this.fetchCoaches(); }
      this.setData(patch);
      return;
    }
    // step 3 起按步骤名驱动（不同流程步骤数不同）
    var stepName = this.data.steps[step];
    if (stepName === '训练形式') {
      const type = this.data.types[typeIndex];
      if (!type) {
        this.showHint('请选择训练形式');
        return;
      }
      if (type.key === 'private') {
        this.fetchCoaches()
          .then(() => this.setData({ step: step + 1 }))
          .catch(() => this.setData({ step: step + 1 }));
      } else {
        this.fetchSeatMap()
          .then(() => this.setData({ step: step + 1 }))
          .catch(() => this.setData({ step: step + 1 }));
      }
      return;
    }
    if (stepName === '选择教练') {
      if (coachIndex < 0) {
        this.showHint('请选择教练');
        return;
      }
      // 教练兼学员标记（教练位=自己的座位）
      var pickedCoach = this.data.coaches[this.data.coachIndex];
      var me = getApp().globalData.member;
      this._coachIsSelf = !!(pickedCoach && me && pickedCoach.id === me.id);
      this.fetchSeatMap()
        .then(() => {
          // 编辑模式换了教练：座位图仍是旧教练快照，释放其教练座位；
          // 教练位回到跟船，待我在座位图中拖拽分配
          var etC2 = this.editTask();
          var picked = this.data.coaches[this.data.coachIndex];
          if (etC2 && etC2.coach_id && picked && picked.id !== etC2.coach_id) {
            // 换教练默认跟船；但保留用户已在座位图拖拽分配的位置
            if (!this._pendingCoachSeat) { this._pendingCoachSeat = 'follow'; }
            var sts = this.data.seats;
            var changed = false;
            for (var i2 = 0; i2 < sts.length; i2++) {
              var occ = sts[i2].occupant || '';
              if (occ.indexOf('教练：') === 0 && sts[i2].occupied) {
                sts[i2] = Object.assign({}, sts[i2], { occupied: false, occupant: '' });
                changed = true;
              }
            }
            if (changed) {
              this.setData({
                seats: sts,
                seatMap: Object.assign({}, this.data.seatMap, { seats: sts })
              });
            }
          }
          this.setData({ step: step + 1 });
        })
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
    const isPrivate = type && type.key === 'private';
    var etSeat = this.editTask();
    var selfGoes = !etSeat || etSeat.selfMigrating !== false;
    if (!slot || !type || !boatType || !boat || (selfGoes && !seat)) {
      this.showHint('请先完成选择');
      return;
    }
    if (isPrivate && !coach) {
      this.showHint('请完成教练选择');
      return;
    }

    const payload = {
      time_slot_id: slot.id,
      boat_type_id: boatType.id,
      boat_id: boat.boat_id,
      kind: type.key
    };
    if (selfGoes) { payload.seat_no = seat.seat_no; }
    // 艇长勾选成员修改：只迁移勾选的成员（否则后端按整组校验与迁移）
    const etSub = this.editTask();
    if (etSub && etSub.memberBookingIds && etSub.memberBookingIds.length) {
      payload.member_booking_ids = etSub.memberBookingIds;
      // 拖拽排座：座位图上的最终分配（我 + 随迁成员名字牌所在行）
      var ms = [];
      var seatRows = this.data.seats;
      for (var si2 = 0; si2 < seatRows.length; si2++) {
        var rr = seatRows[si2];
        if (rr.isFollow) { continue; }   // 跟船位不占座位
        if (selfGoes && si2 === this.data.seatIndex) {
          ms.push({ booking_id: etSub.id, seat_no: rr.seat_no });
        } else if (rr.ghost && rr.booking_id) {
          ms.push({ booking_id: rr.booking_id, seat_no: rr.seat_no });
        }
      }
      payload.member_seats = ms;
    }
    if (isPrivate) {
      payload.coach_id = coach ? coach.id : this.data.seatMap.coach_id;
      if (this.data.boatNature === 'private' && !etSub) {
        // 加入已有私教组：教练位是组的既定属性，不随加入者选择
        payload.coach_position = this.data.seatMap.coach_position || 'follow';
      } else if (this._coachIsSelf && seat) {
        // 教练兼学员：教练位=自己的座位
        payload.coach_position = String(seat.seat_no);
      } else {
        // 新预约私教 / 艇长编辑：教练位为拖拽分配结果（座位号或 follow）
        payload.coach_position = this._pendingCoachSeat ||
          this.data.seatMap.coach_position || 'follow';
      }
    }

    // 星期由日期算出，用于确认层的大字展示
    const week = '日一二三四五六'[new Date(`${slot.date}T00:00:00`).getDay()];
    var rows2 = [
      {
        label: '艇号',
        value: seat
          ? `${boat.code} · ${seatLabel(seat.seat_no, boatType.code)}`
          : boat.code
      },
      { label: '形式', value: type.label }
    ];
if (isPrivate && coach) { rows2.push({ label: '教练', value: coach.name }); }
    rows2.push({ label: '艇型', value: `${boatType.name} · ${boatType.code}` });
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

  /** 提交请求已结束：tab 栏若还挂着「提交中离开」提示，关掉它（提示的原因已不存在） */
  _closeLeavePrompt() {
    const bar = typeof this.getTabBar === 'function' ? this.getTabBar() : null;
    if (bar && bar.data && bar.data.modifyShow) {
      bar.setData({ modifyShow: false });
    }
  },

  /** 第二步：落库（含「约完不可取消」的二次确认） */
  doSubmit(payload) {
    this.setData({ submitting: true });
    // 发起提交时的流程序号：回调里发现变了 = 提交期间用户确认离开、流程已被清空
    const seq = this._flowSeq;
    if (this._editMode) {
      api
        .modifyBooking(this.editTask().id, payload)
        .then(() => {
          this._closeLeavePrompt();
          // 修改成功：不弹提示窗，退出编辑态后直接回到我的约课
          this._prefill = null;   // 流程结束：清课表预选
          this.setData({ submitting: false });
          this.exitEditMode();
          wx.navigateTo({ url: '/pages/my-bookings/index' });
        })
        .catch((e) => {
          this._closeLeavePrompt();
          this.setData({ submitting: false });
          if (seq !== this._flowSeq) {
            // 流程已被清空：不把页面送回座位步骤，只提示结果
            wx.showToast({ title: (e && e.message) || '修改未成功', icon: 'none' });
            return;
          }
          if (e && e.message && e.message.indexOf('该座位刚被预约') >= 0) {
            this.fetchSeatMap();
            this.setData({ step: 3, confirmShow: false });
            this.showHint(e.message);
            return;
          }
          this.setData({
            errorShow: true,
            errorMsg: (e && e.message) || '修改失败，请稍后重试'
          });
        });
      return;
    }
    api
      .submitBooking(payload)
      .then((data) => {
        this._closeLeavePrompt();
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
        // 预约成功：不弹提示窗，重置流程后直接回到我的约课
        this._prefill = null;   // 流程结束：清课表预选
        this.setData({ submitting: false, requireConfirm: false, okShow: false, step: 0, slotIndex: -1 });
        this.fetchSlots();
        wx.navigateTo({ url: '/pages/my-bookings/index' });
      })
      .catch((e) => {
        this._closeLeavePrompt();
        this.setData({ submitting: false });
        if (seq !== this._flowSeq) {
          // 流程已被清空：不把页面送回座位步骤，只提示结果
          wx.showToast({ title: (e && e.message) || '预约未成功', icon: 'none' });
          return;
        }
        if (e && e.message && e.message.indexOf('该座位刚被预约') >= 0) {
          this.fetchSeatMap();
          this.setData({ step: 3, confirmShow: false });
          this.showHint(e.message);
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

  /** 流程提示（家族弹窗）：仅告知，关闭后停留在当前步骤 */
  showHint(msg) {
    this.setData({ hintShow: true, hintMsg: msg });
  },

  closeHint() {
    this.setData({ hintShow: false });
  },

  /** 预约成功弹窗确认：跳转我的约课（修改成功同此） */
  okConfirm() {
    if (this._editMode) {
      this.exitEditMode();
      // my-bookings 不在 tabBar（从「我的」页进入），必须 navigateTo，switchTab 会静默失败
      wx.navigateTo({ url: '/pages/my-bookings/index' });
      return;
    }
    // 新预约：重置流程后跳转我的约课（返回时落在步骤1的全新流程）
    this.setData({ okShow: false, step: 0, slotIndex: -1 });
    this.fetchSlots();
    wx.navigateTo({ url: '/pages/my-bookings/index' });
  },

  noop() {},

  /** 右滑屏幕回到上一步（座位拖拽步骤禁用，避免与名字牌拖拽冲突） */
  pageTouchStart(e) {
    this._swipeFrom = { x: e.touches[0].clientX, y: e.touches[0].clientY };
  },

  pageTouchEnd(e) {
    if (!this._swipeFrom) return;
    var dx = e.changedTouches[0].clientX - this._swipeFrom.x;
    var dy = e.changedTouches[0].clientY - this._swipeFrom.y;
    this._swipeFrom = null;
    // 纵向为主的触点 = 名字牌拖拽，不触发右滑；水平右滑（含屏幕边沿起滑）回上一步
    if (Math.abs(dy) >= Math.abs(dx)) { return; }
    if (this.data.step > 0 && dx > 80) {
      this.prev();
    }
  },
});
