const api = require('../../utils/api.js');

Page({
  data: {
    list: [],
    loading: true,
    unread: 0
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 2 });
      this.getTabBar().refreshBadge();
    }
    this.fetchList();
  },

  onPullDownRefresh() {
    this.fetchList().finally(() => wx.stopPullDownRefresh());
  },

  fetchList() {
    this.setData({ loading: true });
    return api
      .messages({ limit: 100 })
      .then((data) => {
        this.setData({ list: data.items || [], unread: data.unread || 0 });
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  onTap(e) {
    const index = e.currentTarget.dataset.index;
    const item = this.data.list[index];
    if (!item) return;
    if (!item.read_at) {
      api.readMessage(item.id).catch(() => {});
      this.setData({ [`list[${index}].read_at`]: new Date().toISOString() });
      this.setData({ unread: Math.max(0, this.data.unread - 1) });
      if (typeof this.getTabBar === 'function' && this.getTabBar()) {
        this.getTabBar().refreshBadge();
      }
    }
    if (item.type === 'reschedule_offer' && item.ref_id) {
      wx.navigateTo({ url: '/pages/booking/index?reschedule=1' });
    }
  },

  readAll() {
    api
      .readAllMessages()
      .then(() => {
        wx.showToast({ title: '已全部标为已读', icon: 'success' });
        this.fetchList();
      })
      .catch(() => {});
  }
});
