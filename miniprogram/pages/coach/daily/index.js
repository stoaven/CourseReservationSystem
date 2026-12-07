const api = require('../../../utils/api.js');

Page({
  data: {
    dates: [],
    dateIndex: 0,
    list: [],
    selected: [],
    groups: [],
    loading: true
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 1 });
    }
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
  },

  onDateChange(e) {
    this.setData({ dateIndex: e.detail.value, selected: [], groups: [] });
    this.fetchList();
  },

  fetchList() {
    const date = this.data.dates[this.data.dateIndex].value;
    this.setData({ loading: true });
    api
      .coachDailyList({ date })
      .then((data) => {
        // 按时段分块：当日每个课次一块，块内一行一条预约
        const bySlot = {};
        (data.items || []).forEach((it) => {
          (bySlot[it.time_slot_id] = bySlot[it.time_slot_id] || []).push(it);
        });
        const groups = (data.slots || []).map((sl) => ({
          slotId: sl.id,
          startText: sl.start_text,
          endText: sl.end_text,
          items: bySlot[sl.id] || []
        }));
        this.setData({ groups });
      })
      .catch(() => {})
      .finally(() => this.setData({ loading: false }));
  },

  toggleSelect(e) {
    const id = e.currentTarget.dataset.id;
    const selected = this.data.selected.slice();
    const idx = selected.indexOf(id);
    const nowChecked = idx < 0;
    if (idx >= 0) {
      selected.splice(idx, 1);
    } else {
      selected.push(id);
    }
    // 同步嵌套列表项的勾选状态，驱动勾选框样式变化
    const updates = { selected };
    this.data.groups.forEach((g, gi) => {
      g.items.forEach((b, bi) => {
        if (b.id === id) {
          updates[`groups[${gi}].items[${bi}].selected`] = nowChecked;
        }
      });
    });
    this.setData(updates);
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
