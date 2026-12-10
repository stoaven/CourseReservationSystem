const api = require('../../../utils/api.js');
const seatLabel = require('../../../utils/seat.js').seatLabel;

Page({
  data: {
    dateStr: '',
    dateText: '',
    dateLabels: [],
    dateIndex: 0,
    slotGroups: [],
    loading: true,
    dlgShow: false,
    dlgTitle: '',
    dlgMsg: ''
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
    // 日期选择框选项来自 slots/dates（异步）：就绪后对齐当前选中日期
    this._buildDateOptions().then((opts) => {
      var idx = (this._dateValues || []).indexOf(this.data.dateStr);
      this.setData({
        dateLabels: opts.labels,
        dateIndex: idx >= 0 ? idx : opts.idx
      });
    });
    // 展示当天全部课次（名单不再限定单一时段）
    this.loadDate(today);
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

  /** 某日课表一次拿到：展示该日全部课次 */
  loadDate(dateStr) {
    this.setData({ loading: true });
    api
      .scheduleDaily({ date: dateStr })
      .then((data) => this._deriveBoats(data))
      .catch(() => this.setData({ loading: false }));
  },

  /** 全天静默刷新：点名等写操作后名单原位更新——不进加载态，列表不闪（仍走 schedule/daily） */
  refreshDay() {
    var seq = (this._refreshSeq = (this._refreshSeq || 0) + 1);
    var dateStr = this.data.dateStr;
    api
      .scheduleDaily({ date: dateStr })
      .then((data) => {
        // 丢弃过期结果：期间又点过圆圈（这次刷新带的是点击前的旧状态）、
        // 又刷新过一次，或已切换日期
        if (seq !== this._refreshSeq || dateStr !== this.data.dateStr) { return; }
        this._deriveBoats(data);
      })
      .catch((err) => {
        // 刷新失败：保留现有名单，不动 loading（请求层已 toast）
        console.error('[checkin] 刷新失败:', err);
      });
  },

  /** 从课表日视图派生名单：按时间段分组（时间胶囊 + 该时段课次卡） */
  _deriveBoats(data) {
    var bySlot = [];
    var map = {};
    var srv = {};   // 每条预约在服务端的最新状态（点名失败时据此回退）
    (data.groups || []).forEach((g) => {
      var sg = map[g.slot_id];
      if (!sg) {
        sg = {
          key: 's' + g.slot_id,
          slot_id: g.slot_id,
          timeText: (g.slot_text || '').replace('-', ' - '),
          opensAt: this._opensAt(g.slot_text),
          boats: []
        };
        map[g.slot_id] = sg;
        bySlot.push(sg);
      }
      sg.boats.push({
        key: g.slot_id + '_' + g.boat_id,
        boat_code: g.boat_code,
        kind_text: g.kind_text,
        boat_type_name:
          g.members && g.members[0] ? g.members[0].boat_type_name : '',
        count: g.members ? g.members.length : 0,
        bookings: (g.members || []).map((m) => {
          srv[m.id] = m.status;
          return {
            id: m.id,
            create_time: m.create_time,
            actual_name: m.actual_name,
            actual_is_guest: m.actual_is_guest,
            booked_by_name: m.booked_by_name,
            is_proxy: m.is_proxy,
            seat_no: m.seat_no,
            seat_label: seatLabel(m.seat_no, g.boat_type_code),
            status: m.status,
            status_text: m.status_text,
            // 点名是否已开放（课次开始前 60 分钟）
            open: Date.now() >= sg.opensAt
          };
        })
      });
    });
    // 以这次拉到的为服务端现状；排队的点击记录一并清掉
    // （点名后的刷新只在点击全部返回后才发出，所以此刻没有在途的点击）
    this._srv = srv;
    this._latest = {};
    this.setData({ slotGroups: bySlot, loading: false });
  },

  /** 课次点名开放时刻（开始前 60 分钟）的时间戳；解析不出时为 NaN（视为未开放） */
  _opensAt(slotText) {
    var start = (slotText || '').split('-')[0];
    return new Date(this.data.dateStr + 'T' + start + ':00').getTime() - 60 * 60 * 1000;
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

  /** 点状态圆圈：深灰（未点名）→ 浅绿（到）→ 淡红（缺）→ 浅绿 … 循环。
   *  已开放的课次点击即变色（先显示预期状态），请求按点击先后逐个发送，
   *  全部返回后静默刷新名单；某次失败则这一条退回服务端状态并弹原因。 */
  mark(e) {
    var id = Number(e.currentTarget.dataset.id);
    var loc = this._findBooking(id);
    if (!loc || !this._srv) { return; }
    var next = loc.status === 'attended' ? 'absent' : 'attended';
    this._latest = this._latest || {};
    this._latest[id] = next;
    // 未开放的课次不预先变色：否则会闪一下又退回（结果以服务端为准）
    if (loc.open) { this._paint(id, next); }
    // 在途的刷新带的是点击前的旧状态，回来会盖掉刚变的颜色：作废它
    this._refreshSeq = (this._refreshSeq || 0) + 1;
    this._pendingMarks = (this._pendingMarks || 0) + 1;
    this._markChain = (this._markChain || Promise.resolve())
      .catch(() => {})   // 上一环意外出错也不中断后面的点击
      .then(() =>
        api.coachMark(id, next).then(
          () => {
            this._srv[id] = next;
            if (this._latest[id] === next) { this._paint(id, next); }
          },
          (err) => {
            // 这一条之后还有点击在排队时不回退，以最后一下为准
            if (this._latest[id] === next) {
              this._paint(id, this._srv[id]);
              this.showDlg('无法签到', (err && err.message) || '请稍后重试');
            }
          }
        )
      )
      .catch((err) => {
        // 页面自身处理出错（如弹窗时页面已关闭）：记日志即可，请求失败已在上面处理
        console.error('[checkin] 点名处理出错:', err);
      })
      .then(() => {
        this._pendingMarks -= 1;
        if (this._pendingMarks === 0) { this.refreshDay(); }
      });
  },

  /** 按 id 定位名单里的一条预约：返回它的 setData 路径、当前展示的状态、点名是否已开放 */
  _findBooking(id) {
    var groups = this.data.slotGroups;
    for (var si = 0; si < groups.length; si++) {
      var boats = groups[si].boats;
      for (var bi = 0; bi < boats.length; bi++) {
        var list = boats[bi].bookings;
        for (var ci = 0; ci < list.length; ci++) {
          if (list[ci].id === id) {
            return {
              // 该条预约在 data 里的路径（setData 用）
              path: 'slotGroups[' + si + '].boats[' + bi + '].bookings[' + ci + ']',
              status: list[ci].status,
              open: list[ci].open
            };
          }
        }
      }
    }
    return null;
  },

  /** 更新某条预约展示的状态（状态圈随之变色），并标记为「点击所致」：勾/叉出现时带落定动画 */
  _paint(id, status) {
    if (status === undefined || status === null) { return; }
    var loc = this._findBooking(id);
    if (loc && loc.status !== status) {
      var patch = {};
      patch[loc.path + '.status'] = status;
      patch[loc.path + '.stamped'] = true;
      this.setData(patch);
    }
  }
});
