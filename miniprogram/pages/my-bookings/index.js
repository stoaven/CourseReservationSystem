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
        // 分组规则（手机本地时钟计算）：三大组内再按日期分块
        //   即将到来：从当前时刻起、未来 7×24 小时内开始的课次（不含已取消）
        //   今天：今天的全部课次（含已取消、含已开始）
        //   历史：开始时间在最近 72 小时内、且已开始的课次（含已取消）
        const raw = data.groups || [];
        const uniq = {};
        raw.forEach((x) => {
          (x.items || []).forEach((b) => { uniq[b.id] = b; });
        });
        const items = Object.keys(uniq).map((k) => uniq[k]);

        const dstr = (offset) => {
          const d = new Date(Date.now() - offset * 86400000);
          return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        };

        const nowTs = Date.now();
        const upMin = nowTs;
        const upMax = nowTs + 7 * 24 * 3600000;
        const histMax = nowTs - 1000;            // 已开始（now-1s 前）
        const histMin = nowTs - 72 * 3600000;    // 最近 72 小时
        const toTs = (b) =>
          new Date(`${b.date_text}T${b.start_text}:00`).getTime();
        const todayStr = dstr(0);                // 今天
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

        const upcoming = items.filter((b) => {
          const t = toTs(b);
          return b.status !== 'cancelled' && t > upMin && t <= upMax;
        });
        const today = items.filter((b) => b.date_text === todayStr);
        const history = items.filter((b) => {
          const t = toTs(b);
          return t <= histMax && t >= histMin;
        });

        this.setData({
          groups: [
            { key: 'upcoming', label: '即将到来', count: upcoming.length, days: byDate(upcoming, true) },
            { key: 'today', label: '今天', count: today.length, days: byDate(today, true) },
            { key: 'history', label: '历史', count: history.length, days: byDate(history, false) }
          ].filter((x) => x.days.length > 0)
        });
      })
      .catch((e) => {
        console.error('[my-bookings] 加载失败:', e);
      })
      .finally(() => this.setData({ loading: false }));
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
