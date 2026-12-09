const api = require('../../../utils/api.js');

Page({
  data: {
    slotId: null,
    slotText: '',
    slotOptions: [],
    slotIndex: 0,
    boats: [],
    loading: true,
    freeBoats: [],
    dlgShow: false,
    dlgTitle: '',
    dlgMsg: '',
    adjShow: false,
    adjBookingId: null,
    adjBoats: []
  },

  onLoad(options) {
    const slotId = Number(options.slot_id);
    if (slotId) {
      this.setData({ slotId });
      this.fetchRollcall();
      this.loadSlotOptions();
      return;
    }
    // 无 slot_id 进入（如「我的」页入口）：自动选定今天的时段，
    // 同一份课表数据兼作时段选择框选项
    this.pickDefaultSlot();
  },

  _todayStr() {
    var d = new Date();
    return d.getFullYear() + '-' +
      String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  },

  /** 今日课表一次拿到：无参进入自动选时段；同时构建时段选择框选项 */
  pickDefaultSlot() {
    var today = this._todayStr();
    api
      .scheduleDaily({ date: today })
      .then((data) => {
        this._applySlotOptions(data);
        const items = data.slots || [];
        if (!items.length) {
          this.showDlg('提示', '今日没有可点名的时段');
          return;
        }
        // 优先正在进行的时段；其次第一个未开始的；全天已结束则取最后一个
        var now = new Date();
        var pick = null;
        for (var i = 0; i < items.length; i++) {
          var st = new Date(today + 'T' + items[i].start_text + ':00');
          var en = new Date(today + 'T' + items[i].end_text + ':00');
          if (now >= st && now <= en) { pick = items[i]; break; }
        }
        if (!pick) {
          for (var j = 0; j < items.length; j++) {
            var st2 = new Date(today + 'T' + items[j].start_text + ':00');
            if (now < st2) { pick = items[j]; break; }
          }
          if (!pick) { pick = items[items.length - 1]; }
        }
        this.setData({ slotId: pick.id });
        this.fetchRollcall();
      })
      .catch(() => {});
  },

  /** 时段选择框数据：今日各课次 + 预约人数（带 slot_id 进入时补拉） */
  loadSlotOptions() {
    api
      .scheduleDaily({ date: this._todayStr() })
      .then((data) => this._applySlotOptions(data))
      .catch(() => {});
  },

  _applySlotOptions(data) {
    var counts = {};
    (data.items || []).forEach((x) => {
      counts[x.time_slot_id] = (counts[x.time_slot_id] || 0) + 1;
    });
    var opts = (data.slots || []).map((s) => ({
      id: s.id,
      label: s.start_text + '-' + s.end_text +
        (counts[s.id] ? ' · ' + counts[s.id] + ' 人' : ' · 空闲')
    }));
    this._slotIds = opts.map((o) => o.id);
    var idx = this._slotIds.indexOf(this.data.slotId);
    this.setData({
      slotOptions: opts.map((o) => o.label),
      slotIndex: idx >= 0 ? idx : 0
    });
  },

  /** 时间选择框：切换点名时段 */
  onSlotPick(e) {
    var idx = Number(e.detail.value);
    var id = this._slotIds ? this._slotIds[idx] : null;
    if (!id || id === this.data.slotId) return;
    this.setData({ slotId: id, slotIndex: idx });
    this.fetchRollcall();
  },

  fetchRollcall() {
    this.setData({ loading: true });
    api
      .coachCheckin(this.data.slotId)
      .then((data) => {
        this.setData({
          boats: data.boats || [],
          slotText: data.slot_text || '',
          freeBoats: data.free_boats || []
        });
        // 选择框选中位与当前时段对齐（带参进入/自动选定后同步）
        var idx = (this._slotIds || []).indexOf(this.data.slotId);
        if (idx >= 0 && idx !== this.data.slotIndex) {
          this.setData({ slotIndex: idx });
        }
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  showDlg(title, msg) {
    this.setData({ dlgShow: true, dlgTitle: title, dlgMsg: msg });
  },

  closeDlg() {
    this.setData({ dlgShow: false });
  },

  noop() {},

  mark(e) {
    const { id, status } = e.currentTarget.dataset;
    api
      .coachMark(id, status)
      .then(() => {
        this.fetchRollcall();
        this.showDlg('操作成功', status === 'attended' ? '已签到' : '已记缺勤');
      })
      .catch((err) => {
        this.showDlg('无法签到', (err && err.message) || '请稍后重试');
      });
  },

  adjust(e) {
    const id = e.currentTarget.dataset.id;
    const freeBoats = this.data.freeBoats || [];
    if (!freeBoats.length) {
      this.showDlg('无法改派', '本课次没有空闲艇可改派');
      return;
    }
    this.setData({ adjShow: true, adjBookingId: id, adjBoats: freeBoats });
  },

  pickAdjust(e) {
    const boatId = e.currentTarget.dataset.id;
    const bookingId = this.data.adjBookingId;
    this.setData({ adjShow: false });
    api
      .coachAdjust(bookingId, { boat_id: boatId })
      .then(() => {
        this.fetchRollcall();
        this.showDlg('操作成功', '已改派到空闲艇');
      })
      .catch((err) => {
        this.showDlg('无法改派', (err && err.message) || '请稍后重试');
      });
  },

  closeAdjust() {
    this.setData({ adjShow: false });
  }
});
