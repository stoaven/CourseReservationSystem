const api = require('../../../utils/api.js');

Page({
  data: {
    slotId: null,
    slotText: '',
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
      return;
    }
    // 无 slot_id 进入（如「我的」页入口）：自动选定今天的时段
    this.pickDefaultSlot();
  },

  pickDefaultSlot() {
    var d = new Date();
    var today = d.getFullYear() + '-' +
      String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
    // 课表日视图：一次拿到今日全部课次（含空时段），不再请求 booking 侧 slots
    api
      .scheduleDaily({ date: today })
      .then((data) => {
        const items = data.slots || [];
        if (!items.length) {
          this.showDlg('提示', '今日没有可点名的时段');
          return;
        }
        // 优先选正在进行的时段，其次取第一个未开始的
        var now = new Date();
        var pick = null;
        for (var i = 0; i < items.length; i++) {
          var st = new Date(today + 'T' + items[i].start_text + ':00');
          var en = new Date(today + 'T' + items[i].end_text + ':00');
          if (now >= st && now <= en) { pick = items[i]; break; }
        }
        if (!pick) { pick = items[0]; }
        this.setData({ slotId: pick.id });
        this.fetchRollcall();
      })
      .catch(() => {});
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
