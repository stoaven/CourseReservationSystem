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
    this.setData({ dlgShow: true, dlgDate: cell.date, dlgGroups: [] });
    api
      .scheduleDaily({ date: cell.date })
      .then((data) => {
        // 当日可能多个时段：逐时段取同场伙伴分组后合并（样式与规则完全一致）
        const slots = data.slots || [];
        return Promise.all(
          slots.map((s) =>
            api.slotMates(s.id).then((d) => ({ slot: s, groups: this.buildMateGroups(d) }))
          )
        );
      })
      .then((results) => {
        var groups = [];
        (results || []).forEach(function (r) {
          r.groups.forEach(function (g) {
            var g2 = { header: g.header, names: g.names };
            if (results.length > 1) {
              g2.header = r.slot.start_text + '-' + r.slot.end_text + ' · ' + g.header;
            }
            groups.push(g2);
          });
        });
        this.setData({ dlgGroups: groups });
      })
      .catch(() => {
        this.setData({ dlgGroups: [] });
      });
  },

  closeDlg() {
    this.setData({ dlgShow: false });
  },

  noop() {}
});
