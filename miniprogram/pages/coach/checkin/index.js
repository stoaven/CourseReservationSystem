const api = require('../../../utils/api.js');

Page({
  data: {
    slotId: null,
    slotText: '',
    boats: [],
    loading: true,
    freeBoats: []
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

  mark(e) {
    const { id, status } = e.currentTarget.dataset;
    api
      .coachMark(id, status)
      .then(() => {
        wx.showToast({ title: status === 'attended' ? '已签到' : '已记缺勤', icon: 'success' });
        this.fetchRollcall();
      })
      .catch(() => {});
  },

  adjust(e) {
    const id = e.currentTarget.dataset.id;
    const freeBoats = this.data.freeBoats || [];
    if (!freeBoats.length) {
      wx.showToast({ title: '本课次没有空闲艇可改派', icon: 'none' });
      return;
    }
    const labels = freeBoats.map((b) => `${b.boat_type_name} #${b.boat_code}`);
    wx.showActionSheet({
      itemList: labels,
      success: (r) => {
        api
          .coachAdjust(id, { boat_id: freeBoats[r.tapIndex].id })
          .then(() => {
            wx.showToast({ title: '已改派', icon: 'success' });
            this.fetchRollcall();
          })
          .catch(() => {});
      }
    });
  }
});
