const api = require('../../../utils/api.js');

Page({
  data: {
    slotId: null,
    slotText: '',
    slotOptions: [],
    slotIndex: 0,
    dateStr: '',
    dateText: '',
    dateLabels: [],
    dateIndex: 0,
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

  /** 日期选项数据源：/api/booking/slots/dates，今日起 15 天（含今日）；
   *  接口失败时回退到本地窗口，保证选择框始终可用 */
  _buildDateOptions() {
    var start = this._todayStr();
    var endD = new Date();
    endD.setDate(endD.getDate() + 14);
    var end = endD.getFullYear() + '-' +
      String(endD.getMonth() + 1).padStart(2, '0') + '-' +
      String(endD.getDate()).padStart(2, '0');
    return api
      .slotDates({ start: start, end: end })
      .then((data) => {
        var values = (data.items || []).map((x) => x.date);
        if (!values.length) { values = [start]; }
        return values;
      })
      .catch(() => {
        var values = [];
        for (var off = 0; off <= 14; off++) {
          var d = new Date();
          d.setDate(d.getDate() + off);
          values.push(d.getFullYear() + '-' +
            String(d.getMonth() + 1).padStart(2, '0') + '-' +
            String(d.getDate()).padStart(2, '0'));
        }
        return values;
      })
      .then((values) => {
        this._dateValues = values;
        var labels = values.map((v) => this._fmtDate(v));
        var idx = values.indexOf(this._todayStr());
        return { labels: labels, idx: idx >= 0 ? idx : 0 };
      });
  },

  onLoad(options) {
    var today = this._todayStr();
    this.setData({
      dateStr: today,
      dateText: this._fmtDate(today)
    });
    const slotId = Number(options.slot_id);
    if (slotId) {
      this.setData({ slotId });
      this.fetchRollcall();
      this.loadSlotOptions();
      this._buildDateOptions().then((opts) => {
        var idx = (this._dateValues || []).indexOf(this.data.dateStr);
        this.setData({
          dateLabels: opts.labels,
          dateIndex: idx >= 0 ? idx : opts.idx
        });
      });
      return;
    }
    // 无 slot_id 进入（如「我的」页入口）：自动选定今天的时段，
    // 同一份课表数据兼作时段选择框选项
    this.loadDate(today);
    // 日期选择框选项来自 slots/dates（异步）：就绪后对齐当前选中日期
    this._buildDateOptions().then((opts) => {
      var idx = (this._dateValues || []).indexOf(this.data.dateStr);
      this.setData({
        dateLabels: opts.labels,
        dateIndex: idx >= 0 ? idx : opts.idx
      });
    });
  },

  _todayStr() {
    var d = new Date();
    return d.getFullYear() + '-' +
      String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  },

  /** 2026-12-10 → 12月10日 星期四 */
  _fmtDate(str) {
    var d = new Date(str + 'T00:00:00');
    var week = '日一二三四五六'[d.getDay()];
    return (d.getMonth() + 1) + '月' + d.getDate() + '日 星期' + week;
  },

  /** 某日课表一次拿到：自动选时段并进入点名；同时刷新时段选择框选项 */
  loadDate(dateStr) {
    api
      .scheduleDaily({ date: dateStr })
      .then((data) => {
        this._applySlotOptions(data);
        var pick = this._pickSlot(data.slots || [], dateStr);
        if (!pick) {
          this.showDlg('提示', '该日期没有可点名的时段');
          this.setData({ boats: [], slotText: this.data.dateText });
          return;
        }
        this.setData({ slotId: pick.id });
        this.fetchRollcall();
      })
      .catch(() => {});
  },

  /** 选时段策略：进行中 > 第一个未开始 > 全天最后一个 */
  _pickSlot(items, dateStr) {
    if (!items.length) return null;
    var now = new Date();
    for (var i = 0; i < items.length; i++) {
      var st = new Date(dateStr + 'T' + items[i].start_text + ':00');
      var en = new Date(dateStr + 'T' + items[i].end_text + ':00');
      if (now >= st && now <= en) { return items[i]; }
    }
    for (var j = 0; j < items.length; j++) {
      var st2 = new Date(dateStr + 'T' + items[j].start_text + ':00');
      if (now < st2) { return items[j]; }
    }
    return items[items.length - 1];
  },

  /** 日期选择框：切换日期后时段与点名联动刷新 */
  onDatePick(e) {
    var idx = Number(e.detail.value);
    var v = (this._dateValues || [])[idx];
    if (!v || v === this.data.dateStr) return;
    this.setData({ dateStr: v, dateText: this._fmtDate(v), dateIndex: idx });
    this.loadDate(v);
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
