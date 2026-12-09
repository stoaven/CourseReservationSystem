const api = require('../../../utils/api.js');
const seatLabel = require('../../../utils/seat.js').seatLabel;

Page({
  data: {
    slotId: null,
    slotTimeText: '',
    dayChip: '',
    dateStr: '',
    dateText: '',
    dateLabels: [],
    dateIndex: 0,
    boats: [],
    loading: true,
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
      this.refreshDay();
      this._buildDateOptions().then((opts) => {
        var idx = (this._dateValues || []).indexOf(this.data.dateStr);
        this.setData({
          dateLabels: opts.labels,
          dateIndex: idx >= 0 ? idx : opts.idx
        });
      });
      return;
    }
    // 无 slot_id 进入（如「我的」页入口）：自动选定今天的时段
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

  /** 某日课表一次拿到：自动选时段（或沿用指定的今日时段）并渲染名单 */
  loadDate(dateStr, fixedSlotId) {
    this.setData({ loading: true });
    api
      .scheduleDaily({ date: dateStr })
      .then((data) => {
        var slots = data.slots || [];
        var pick = null;
        if (fixedSlotId) {
          for (var k = 0; k < slots.length; k++) {
            if (slots[k].id === fixedSlotId) { pick = { id: fixedSlotId }; break; }
          }
        }
        if (!pick) { pick = this._pickSlot(slots, dateStr); }
        if (!pick) {
          this.showDlg('提示', '该日期没有可点名的时段');
          this.setData({ boats: [], loading: false });
          return;
        }
        this.setData({ slotId: pick.id });
        this._deriveBoats(data, pick.id);
      })
      .catch(() => this.setData({ loading: false }));
  },

  /** 保时段刷新：签到/改派等写操作后按当前时段重渲染（仍走 schedule/daily） */
  refreshDay() {
    this.setData({ loading: true });
    api
      .scheduleDaily({ date: this.data.dateStr })
      .then((data) => this._deriveBoats(data, this.data.slotId))
      .catch(() => this.setData({ loading: false }));
  },

  /** 从课表日视图派生名单：当前时段的艇组卡片数据（不再请求 rollcall） */
  _deriveBoats(data, slotId) {
    var boats = (data.groups || [])
      .filter((g) => g.slot_id === slotId)
      .map((g) => ({
        boat_id: g.boat_id,
        boat_code: g.boat_code,
        kind_text: g.kind_text,
        boat_type_name:
          g.members && g.members[0] ? g.members[0].boat_type_name : '',
        count: g.members ? g.members.length : 0,
        bookings: (g.members || []).map((m) => ({
          id: m.id,
          actual_name: m.actual_name,
          actual_is_guest: m.actual_is_guest,
          booked_by_name: m.booked_by_name,
          is_proxy: m.is_proxy,
          seat_no: m.seat_no,
          seat_label: seatLabel(m.seat_no, g.boat_type_code),
          status: m.status,
          status_text: m.status_text
        }))
      }));
    var s = null;
    for (var i = 0; i < (data.slots || []).length; i++) {
      if (data.slots[i].id === slotId) { s = data.slots[i]; break; }
    }
    this.setData({
      boats: boats,
      slotTimeText: s ? s.start_text + ' - ' + s.end_text : '',
      dayChip: (this.data.dateText || '').replace('星期', '周'),
      loading: false
    });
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
        this.refreshDay();
        this.showDlg('操作成功', status === 'attended' ? '已签到' : '已记缺勤');
      })
      .catch((err) => {
        this.showDlg('无法签到', (err && err.message) || '请稍后重试');
      });
  },

  adjust(e) {
    const id = e.currentTarget.dataset.id;
    // 改派候选按需拉取：该时段空闲艇（独立轻量接口，不再依赖 rollcall）
    api
      .coachFreeBoats(this.data.slotId)
      .then((data) => {
        const list = data.free_boats || [];
        if (!list.length) {
          this.showDlg('无法改派', '本课次没有空闲艇可改派');
          return;
        }
        this.setData({ adjShow: true, adjBookingId: id, adjBoats: list });
      })
      .catch((err) => {
        this.showDlg('无法改派', (err && err.message) || '请稍后重试');
      });
  },

  pickAdjust(e) {
    const boatId = e.currentTarget.dataset.id;
    const bookingId = this.data.adjBookingId;
    this.setData({ adjShow: false });
    api
      .coachAdjust(bookingId, { boat_id: boatId })
      .then(() => {
        this.refreshDay();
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
