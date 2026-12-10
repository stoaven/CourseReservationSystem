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
    dlgGroups: [],
    // 弹窗内选中的艇分组 {ti, bi}：去约课时带入其预约信息
    dlgSel: null,
    noBookShow: false
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 1 });
      this.getTabBar().refreshRole();
    }
    // 无会员角色：去约课按钮置灰不可用
    var m = getApp().globalData.member;
    var canBook = !m || (m.role_bits & 1) !== 0;
    if (this.data.canBook !== canBook) {
      this.setData({ canBook: canBook });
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
        boats: 0,
        mine: 0        // 当天我还待参加的训练数（课次未结束；>0 时日期框右上角显示小红点）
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
              boats: map[c.date].boats,
              amPeople: map[c.date].am_people || 0,
              amBoats: map[c.date].am_boats || 0,
              pmPeople: map[c.date].pm_people || 0,
              pmBoats: map[c.date].pm_boats || 0,
              mine: map[c.date].mine || 0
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
    this.setData({ dlgShow: true, dlgDate: cell.date, dlgTimeGroups: [], dlgSel: null });
    // 服务端返回按（时段×艇）的分组；前端按时间归组：时间标题下逐艇展示
    api
      .scheduleDaily({ date: cell.date })
      .then((data) => {
        const tgroups = [];
        const map = {};
        var halfSeen = { am: false, pm: false };
        (data.groups || []).forEach((g) => {
          var boatHeader = g.boat_type_code || '-';   // 副行只显示艇型码（不展示训练形式）
          // 课表弹窗只展示名字（含我*/昵称*），不带座位编号
          const names = (g.names || []).map((n) => ({ text: n.text }));
          var parts = (g.slot_text || '-').split('-');
          var t = g.slot_text || '-';
          if (map[t] === undefined) {
            map[t] = tgroups.length;
            // 上午/下午分段：只在每个半日的第一个时段标注
            var hour = parseInt(parts[0], 10) || 0;
            var half = hour < 12 ? 'am' : 'pm';
            var halfLabel = '';
            if (!halfSeen[half]) {
              halfSeen[half] = true;
              halfLabel = half === 'am' ? '上午' : '下午';
            }
            tgroups.push({ start: parts[0] || '', end: parts[1] || '', halfLabel: halfLabel, slotId: g.slot_id, boats: [] });
          }
          tgroups[map[t]].boats.push({
            key: 'b' + g.boat_id,   // 列表键用艇 id：同时段同型艇的 header 相同，不能用 header 作键
            header: boatHeader,
            names: names,
            boatId: g.boat_id,
            // 选中后「去约课」带入：日期/时段/艇型/艇号/形式
            prefill: {
              date: cell.date,
              time_slot_id: g.slot_id,
              boat_type_code: g.boat_type_code,
              boat_code: g.boat_code,
              nature: g.kind_text === '私教课' ? 'private' : 'free'
            }
          });
        });
        // 同时段内按艇型归并：同艇型的艇排成一个艇型组（艇型码整组只显示一次，
        // 并在组的高度内垂直居中）；bi 为该艇在时段内的序号，点选/带入约课按它取数
        tgroups.forEach((tg) => {
          tg.boats.sort((a, b) =>
            a.header < b.header ? -1 : (a.header > b.header ? 1 : a.boatId - b.boatId));
          var typeGroups = [];
          tg.boats.forEach((b, i) => {
            b.bi = i;
            var last = typeGroups[typeGroups.length - 1];
            if (!last || last.header !== b.header) {
              last = {
                tkey: b.key, header: b.header, boats: [],
                // 选中艇型后「去约课」带入：日期/时段/艇型（不指定艇号）
                prefill: {
                  date: b.prefill.date,
                  time_slot_id: b.prefill.time_slot_id,
                  boat_type_code: b.prefill.boat_type_code
                }
              };
              typeGroups.push(last);
            }
            last.boats.push(b);
          });
          tg.typeGroups = typeGroups;
        });
        this.setData({ dlgTimeGroups: tgroups });
      })
      .catch(() => {
        this.setData({ dlgTimeGroups: [] });
      });
  },

  /** 点选时间段：时间块与艇分组互斥，只一个能选中；再点取消 */
  onTimeTap(e) {
    var ti = Number(e.currentTarget.dataset.ti);
    var sel = this.data.dlgSel;
    if (sel && sel.type === 'time' && sel.ti === ti) {
      this.setData({ dlgSel: null });
    } else {
      this.setData({ dlgSel: { type: 'time', ti: ti } });
    }
  },

  /** 点选艇型码：与时间段、艇分组互斥，只一个能选中；再点取消 */
  onTypeTap(e) {
    var ti = Number(e.currentTarget.dataset.ti);
    var gi = Number(e.currentTarget.dataset.gi);
    var sel = this.data.dlgSel;
    if (sel && sel.type === 'type' && sel.ti === ti && sel.gi === gi) {
      this.setData({ dlgSel: null });
    } else {
      this.setData({ dlgSel: { type: 'type', ti: ti, gi: gi } });
    }
  },

  /** 点选艇分组：再次点击取消选中 */
  onBoatTap(e) {
    var ti = Number(e.currentTarget.dataset.ti);
    var bi = Number(e.currentTarget.dataset.bi);
    var sel = this.data.dlgSel;
    if (sel && sel.type === 'boat' && sel.ti === ti && sel.bi === bi) {
      this.setData({ dlgSel: null });
    } else {
      this.setData({ dlgSel: { type: 'boat', ti: ti, bi: bi } });
    }
  },

  closeDlg() {
    this.setData({ dlgShow: false });
  },

  /** 去约课：带入选中内容——艇分组>艇型>时间段>仅日期（三者互斥，最多选中一个） */
  goBooking() {
    if (!this.data.canBook) {
      this.setData({ noBookShow: true });
      return;
    }
    console.log('[prefill] goBooking dlgSel =', JSON.stringify(this.data.dlgSel));
    var sel = this.data.dlgSel;
    var tg = sel ? this.data.dlgTimeGroups[sel.ti] : null;
    var boat = sel && sel.type === 'boat' && tg && tg.boats ? tg.boats[sel.bi] : null;
    if (boat && boat.prefill) {
      console.log('[prefill] set =', JSON.stringify(boat.prefill));
      getApp().globalData.bookingPrefill = boat.prefill;
    } else if (sel && sel.type === 'type' && tg && tg.typeGroups && tg.typeGroups[sel.gi]) {
      // 选中艇型：带入日期+时段+艇型，艇号在约课流程里选
      getApp().globalData.bookingPrefill = tg.typeGroups[sel.gi].prefill;
    } else if (sel && sel.type === 'time' && tg && tg.slotId) {
      console.log('[prefill] set time-only, slot =', tg.slotId);
      // 只选了时间：带入日期+时间
      getApp().globalData.bookingPrefill = { date: this.data.dlgDate, time_slot_id: tg.slotId };
    } else {
      // 未选：至少把当前查看的日期带入
      getApp().globalData.bookingPrefill = { date: this.data.dlgDate };
    }
    this.setData({ dlgShow: false });
    wx.switchTab({ url: '/pages/booking/index' });
  },

  closeNoBook() {
    this.setData({ noBookShow: false });
  },

  noop() {}
});
