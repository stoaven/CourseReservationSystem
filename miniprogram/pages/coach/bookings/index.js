const api = require('../../../utils/api.js');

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
      .coachMine()
      .then((data) => {
        // 按日期分组（今天起 14 天，接口已按时间排序）
        const byDate = {};
        (data.items || []).forEach((b) => {
          (byDate[b.date] = byDate[b.date] || []).push(b);
        });
        const groups = Object.keys(byDate)
          .sort()
          .map((d) => {
            const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
            return { key: d, label: `${d} 周${week}`, items: byDate[d] };
          });
        this.setData({ groups });
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  onCancel(e) {
    const id = e.currentTarget.dataset.id;
    const title = e.currentTarget.dataset.title;
    wx.showModal({
      title: '取消私教预约',
      content: `确定取消「${title}」的私教课吗？会员会收到取消通知。`,
      confirmText: '取消预约',
      confirmColor: '#c0392b',
      success: (r) => {
        if (r.confirm) {
          api
            .coachCancel({ booking_ids: [id] })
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
