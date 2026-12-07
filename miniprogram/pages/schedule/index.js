const api = require('../../utils/api.js');

const WEEK_HEADER = ['日', '一', '二', '三', '四', '五', '六'];

Page({
  data: {
    weekHeader: WEEK_HEADER,
    year: 0,
    month: 0,
    cells: [],
    // 弹窗：当日预约（按艇分组）
    dlgShow: false,
    dlgDate: '',
    dlgGroups: []
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 1 });
    }
    if (!this.data.year) {
      const today = new Date();
      this.buildMonth(today.getFullYear(), today.getMonth() + 1);
    } else {
      // 已有月历：静默刷新当月摘要（新预约/取消后统计保持最新），不动格子选中态
      var y = this.data.year;
      var m = this.data.month;
      var mm = m < 10 ? '0' + m : '' + m;
      var days = new Date(y, m, 0).getDate();
      this.fetchSummary(y + '-' + mm + '-01', y + '-' + mm + '-' + days);
    }
  },

  // 构建某月的日历格子并拉取当月摘要
  buildMonth(year, month) {
    const first = new Date(year, month - 1, 1);
    const lead = first.getDay();                       // 1 号是星期几（0=日）
    const days = new Date(year, month, 0).getDate();   // 当月天数
    const todayStr = this.fmtDate(new Date());
    const mm = month < 10 ? '0' + month : '' + month;
    const cells = [];
    for (var i = 0; i < lead; i++) {
      cells.push({ key: 'lead' + i, day: '', inMonth: false });
    }
    for (var d = 1; d <= days; d++) {
      cells.push({
        key: 'd' + d,
        day: d,
        date: year + '-' + mm + '-' + (d < 10 ? '0' + d : '' + d),
        inMonth: true,
        isToday: this.fmtDate(new Date(year, month - 1, d)) === todayStr,
        people: 0,
        boats: 0
      });
    }
    this.setData({ year, month, cells, selectedDate: null });
    // 摘要：整月范围
    this.fetchSummary(year + '-' + mm + '-01', year + '-' + mm + '-' + days);
  },

  fmtDate(d) {
    var mm = d.getMonth() + 1;
    var dd = d.getDate();
    return d.getFullYear() + '-' + (mm < 10 ? '0' + mm : '' + mm) + '-' + (dd < 10 ? '0' + dd : '' + dd);
  },

  fetchSummary(start, end) {
    api
      .dailySummary({ start: start, end: end })
      .then((data) => {
        const map = {};
        (data.items || []).forEach((x) => { map[x.date] = x; });
        const cells = this.data.cells.map((c) => {
          if (c.inMonth && map[c.date]) {
            return Object.assign({}, c, {
              people: map[c.date].people,
              boats: map[c.date].boats
            });
          }
          return c;
        });
        this.setData({ cells });
      })
      .catch(() => {});
  },

  prevMonth() {
    var y = this.data.year;
    var m = this.data.month - 1;
    if (m === 0) { y -= 1; m = 12; }
    this.buildMonth(y, m);
  },

  nextMonth() {
    var y = this.data.year;
    var m = this.data.month + 1;
    if (m === 13) { y += 1; m = 1; }
    this.buildMonth(y, m);
  },

  // 点日期：弹窗展示当日全部预约（按艇分组）
  onDayTap(e) {
    const cell = this.data.cells[Number(e.currentTarget.dataset.index)];
    if (!cell || !cell.inMonth) return;
    this.setData({ dlgShow: true, dlgDate: cell.date, dlgTimeGroups: [] });
    // 服务端返回按（时段×艇）的分组；前端按时间归组：时间标题下逐艇展示
    api
      .scheduleDaily({ date: cell.date })
      .then((data) => {
        const tgroups = [];
        const map = {};
        (data.groups || []).forEach((g) => {
          var boatHeader = (g.boat_type_code || '-') + ' · ' + g.kind_text;
          // 课表弹窗只展示名字（含我*/昵称*），不带座位编号
          const names = (g.names || []).map((n) => ({ text: n.text }));
          var parts = (g.slot_text || '-').split('-');
          var t = g.slot_text || '-';
          if (map[t] === undefined) {
            map[t] = tgroups.length;
            tgroups.push({ start: parts[0] || '', end: parts[1] || '', boats: [] });
          }
          tgroups[map[t]].boats.push({ header: boatHeader, names: names });
        });
        this.setData({ dlgTimeGroups: tgroups });
      })
      .catch(() => {
        this.setData({ dlgTimeGroups: [] });
      });
  },

  closeDlg() {
    this.setData({ dlgShow: false });
  },

  /** 去约课：关闭弹窗并切换到约课页 */
  goBooking() {
    this.setData({ dlgShow: false });
    wx.switchTab({ url: '/pages/booking/index' });
  },

  noop() {}
});
