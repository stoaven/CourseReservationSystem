const api = require('../../../utils/api.js');

Page({
  data: {
    dates: [],
    dateIndex: 0,
    list: [],
    selected: [],
    loading: true,
    isCoach: false   // 批量取消/勾选/进入点名仅教练可见（入口对所有会员开放）
  },

  onLoad() {
    const dates = [];
    const today = new Date();
    for (let i = 0; i < 14; i += 1) {
      const d = new Date(today.getTime() + i * 86400000);
      const p = (n) => String(n).padStart(2, '0');
      dates.push({
        value: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`,
        label: `${d.getMonth() + 1}月${d.getDate()}日`
      });
    }
    this.setData({ dates });
    this.fetchList();
    api
      .me()
      .then((data) => this.setData({ isCoach: !!data.is_coach }))
      .catch(() => {});
  },

  onDateChange(e) {
    this.setData({ dateIndex: e.detail.value, selected: [] });
    this.fetchList();
  },

  fetchList() {
    const date = this.data.dates[this.data.dateIndex].value;
    this.setData({ loading: true });
    api
      .scheduleDaily({ date })
      .then((data) => {
        this.setData({ list: data.items || [] });
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  toggleSelect(e) {
    const id = e.currentTarget.dataset.id;
    const selected = this.data.selected.slice();
    const idx = selected.indexOf(id);
    if (idx >= 0) {
      selected.splice(idx, 1);
    } else {
      selected.push(id);
    }
    this.setData({ selected });
  },

  goCheckin(e) {
    const slotId = e.currentTarget.dataset.slot;
    wx.navigateTo({ url: `/pages/coach/checkin/index?slot_id=${slotId}` });
  },

  batchCancel() {
    if (!this.data.selected.length) {
      wx.showToast({ title: '请先勾选预约', icon: 'none' });
      return;
    }
    wx.showModal({
      title: '批量取消',
      content: `确定取消选中的 ${this.data.selected.length} 条预约吗？`,
      confirmColor: '#c0392b',
      success: (r) => {
        if (!r.confirm) return;
        api
          .coachCancel({ booking_ids: this.data.selected })
          .then(() => {
            wx.showToast({ title: '已取消', icon: 'success' });
            this.setData({ selected: [] });
            this.fetchList();
          })
          .catch(() => {});
      }
    });
  }
});
