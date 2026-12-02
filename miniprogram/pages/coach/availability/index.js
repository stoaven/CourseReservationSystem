const api = require('../../../utils/api.js');

Page({
  data: {
    dates: [],
    dateIndex: 0,
    slots: [],
    saving: false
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
    this.fetchSlots();
  },

  onDateChange(e) {
    this.setData({ dateIndex: e.detail.value });
    this.fetchSlots();
  },

  fetchSlots() {
    const date = this.data.dates[this.data.dateIndex].value;
    api
      .coachAvailability({ date })
      .then((data) => {
        this.setData({ slots: data.items || [] });
      })
      .catch(() => {});
  },

  toggle(e) {
    const index = e.currentTarget.dataset.index;
    const slots = this.data.slots.slice();
    slots[index] = { ...slots[index], open: !slots[index].open };
    this.setData({ slots });
  },

  save() {
    this.setData({ saving: true });
    const payload = {
      date: this.data.dates[this.data.dateIndex].value,
      slots: this.data.slots.map((s) => ({ time_slot_id: s.id, open: s.open }))
    };
    api
      .coachSetAvailability(payload)
      .then((data) => {
        if (data.cascaded_count > 0) {
          wx.showModal({
            title: '已关闭',
            content: `其中 ${data.cascaded_count} 条私教预约已被取消，会员会收到改约邀请。`,
            showCancel: false
          });
        } else {
          wx.showToast({ title: '已保存', icon: 'success' });
        }
        this.fetchSlots();
      })
      .catch(() => {})
      .finally(() => this.setData({ saving: false }));
  }
});
