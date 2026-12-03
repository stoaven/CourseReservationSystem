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
    this.setData({ slotId });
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
