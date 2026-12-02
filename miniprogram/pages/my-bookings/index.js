const api = require('../../utils/api.js');

Page({
  data: {
    groups: [],
    loading: true
  },

  onShow() {
    this.fetchList();
  },

  onPullDownRefresh() {
    this.fetchList().finally(() => wx.stopPullDownRefresh());
  },

  fetchList() {
    this.setData({ loading: true });
    api
      .myBookings({ limit: 200 })
      .then((data) => {
        this.setData({ groups: data.groups || [] });
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  onCancel(e) {
    const id = e.currentTarget.dataset.id;
    const title = e.currentTarget.dataset.title;
    wx.showModal({
      title: '取消预约',
      content: `确定取消「${title}」吗？`,
      confirmText: '取消预约',
      confirmColor: '#c0392b',
      success: (r) => {
        if (r.confirm) {
          api
            .cancelBooking(id, '会员主动取消')
            .then(() => {
              wx.showToast({ title: '已取消', icon: 'success' });
              this.fetchList();
            })
            .catch(() => {});
        }
      }
    });
  }
});
