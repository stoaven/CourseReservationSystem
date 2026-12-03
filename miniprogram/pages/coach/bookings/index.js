const api = require('../../../utils/api.js');

Page({
  data: {
    groups: [],
    loading: true,
    cfmShow: false,
    cfmId: null,
    cfmTitle: ''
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
        // 分组规则与「我的训练」约课详情一致：
        //   即将到来：未来 14×24 小时内开始（不含已取消），排在最前
        //   今天：今天的全部课次（含已取消、已开始）
        //   历史：开始时间在最近 72 小时内、且已开始的课次（含已取消）
        const raw = data.items || [];
        const nowTs = Date.now();
        const toTs = (b) =>
          new Date(`${b.date}T${b.start_text}:00`).getTime();

        const dstr = (offset) => {
          const d = new Date(Date.now() - offset * 86400000);
          return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        };
        const todayStr = dstr(0);

        // 14×24 小时窗口：从现在起 14 天内开始的课次（不含已取消）
        const maxDate = dstr(-14);
        const upcoming = raw.filter((b) => {
          const t = toTs(b);
          return (
            b.status !== 'cancelled' &&
            t > nowTs &&
            b.date <= maxDate &&
            b.date >= todayStr
          );
        });
        const today = raw.filter((b) => b.date === todayStr);
        const history = raw
          .filter((b) => {
            const t = toTs(b);
            return t <= nowTs - 1000 && t >= nowTs - 3 * 24 * 3600000;
          })
          .sort((a, b) =>
            (b.date + b.start_text).localeCompare(a.date + a.start_text)
          );

        this.setData({
          groups: [
            { key: 'upcoming', label: '即将到来', items: upcoming },
            { key: 'today', label: '今天', items: today },
            { key: 'history', label: '历史', items: history }
          ].filter((x) => x.items.length > 0)
        });
      })
      .catch(() => {})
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
      .coachCancel({ booking_ids: [id] })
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

  noop() {}
});
