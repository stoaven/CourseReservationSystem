const api = require('../../utils/api.js');

Page({
  data: {
    groups: [],
    loading: true,
    cfmShow: false,
    cfmId: null,
    cfmTitle: '',
    matesShow: false,
    matesText: '',
    matesList: []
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
        // 分组规则（手机本地时钟计算）：两大组内再按日期分块
        //   即将到来：从当前时刻起、未来 7×24 小时内开始的课次（不含已取消）
        //   历史预约：已开始且在最近 72 小时内的课次（含已取消）
        //             + 未来 7×24 小时内已取消的预约（便于回看，倒序）
        const raw = data.groups || [];
        const uniq = {};
        raw.forEach((x) => {
          (x.items || []).forEach((b) => { uniq[b.id] = b; });
        });
        const items = Object.keys(uniq).map((k) => uniq[k]);


        const nowTs = Date.now();
        const upMin = nowTs;
        const upMax = nowTs + 7 * 24 * 3600000;
        const histMax = nowTs - 1000;            // 已开始（now-1s 前）
        const histMin = nowTs - 72 * 3600000;    // 最近 72 小时
        const toTs = (b) =>
          new Date(`${b.date_text}T${b.start_text}:00`).getTime();
        const dayLabel = (d) => {
          const parts = d.split('-');
          const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
          return `${Number(parts[1])}月${Number(parts[2])}日 周${week}`;
        };

        const byDate = (list, asc) => {
          const map = {};
          list.forEach((b) => { (map[b.date_text] = map[b.date_text] || []).push(b); });
          const days = Object.keys(map)
            .sort((a, b) => (asc ? a.localeCompare(b) : b.localeCompare(a)));
          return days.map((d) => ({
            date: d,
            label: dayLabel(d),
            items: map[d].sort((a, b) =>
              asc
                ? a.start_text.localeCompare(b.start_text)
                : b.start_text.localeCompare(a.start_text)
            )
          }));
        };

        // 历史预约排序：离现在近的先展现（条目与日期块都按 |Δt| 升序）
        const prox = (b) => Math.abs(toTs(b) - nowTs);
        const byDateProx = (list) => {
          const map = {};
          list.forEach((b) => { (map[b.date_text] = map[b.date_text] || []).push(b); });
          const dayProx = (d) => Math.min(...map[d].map(prox));
          const days = Object.keys(map).sort((a, b) => dayProx(a) - dayProx(b));
          return days.map((d) => ({
            date: d,
            label: dayLabel(d),
            items: map[d].sort((a, b) => prox(a) - prox(b))
          }));
        };

        const upcoming = items.filter((b) => {
          const t = toTs(b);
          return b.status !== 'cancelled' && t > upMin && t <= upMax;
        });
        const history = items.filter((b) => {
          const t = toTs(b);
          if (t <= histMax) return t >= histMin;    // 已开始且在最近 72 小时内（含已取消）
          return b.status === 'cancelled' && t > upMin && t <= upMax;  // 未来 7 天内已取消
        });

        this.setData({
          groups: [
            { key: 'upcoming', label: '即将到来', count: upcoming.length, days: byDate(upcoming, true) },
            { key: 'history', label: '历史预约', count: history.length, days: byDateProx(history) }
          ].filter((x) => x.days.length > 0)
        });
      })
      .catch((e) => {
        console.error('[my-bookings] 加载失败:', e);
      })
      .finally(() => this.setData({ loading: false }));
  },

  /** 修改预约：点击即进入全局编辑状态并跳转约课页 */
  onEdit(e) {
    const d = e.currentTarget.dataset;
    getApp().enterBookingEdit({
      id: d.id,
      date: d.date,
      time_slot_id: Number(d.slot),
      kind: d.kind,
      boat_type_id: Number(d.type),
      coach_id: d.coach ? Number(d.coach) : null
    });
    wx.switchTab({ url: '/pages/booking/index' });
  },

  onCancel(e) {
    const { id, title } = e.currentTarget.dataset;
    this.setData({ cfmShow: true, cfmId: id, cfmTitle: title });
  },

  cfmCancel() {
    this.setData({ cfmShow: false });
  },

  cfmConfirm() {
    const id = this.data.cfmId;
    this.setData({ cfmShow: false });
    api
      .cancelBooking(id, '会员主动取消')
      .then(() => {
        // 刷新后该课次显示「已取消」徽章，即天然反馈
        this.fetchList();
      })
      .catch((err) => {
        wx.showModal({
          title: '取消失败',
          content: (err && err.message) || '请稍后重试',
          showCancel: false,
          confirmText: '知道了'
        });
      });
  },

  /** 查看同时段的其他人预约：数据到位后一次性弹出，避免先闪"暂无" */
  viewMates(e) {
    const slotId = e.currentTarget.dataset.slot;
    const text = e.currentTarget.dataset.text;
    api
      .slotMates(slotId)
      .then((data) => {
        this.setData({
          matesShow: true,
          matesText: text,
          matesList: data.items || []
        });
      })
      .catch(() => {
        // 接口失败也一次性展示（空列表态）
        this.setData({ matesShow: true, matesText: text, matesList: [] });
      });
  },

  closeMates() {
    this.setData({ matesShow: false });
  },

  noop() {}
});
