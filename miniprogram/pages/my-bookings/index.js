const api = require('../../utils/api.js');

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
      .myBookings({ limit: 200 })
      .then((data) => {
        // 分组全部用手机本地时钟计算，不依赖服务器分组的"今天"（服务器时区可能不同）：
        //   即将到来：从当前时刻起、未来 7×24 小时内开始的课次（不含已取消），排在最前
        //   今天：今天日历日的全部课次（含已取消、含已开始）
        //   历史：开始时间在最近 72 小时内、且已开始的课次（含已取消），倒序
        const raw = data.groups || [];
        const all = [];
        raw.forEach((x) => { all.push(...(x.items || [])); });
        // 按 id 去重（同一课次可能出现在多个服务端分组里）
        const uniq = {};
        all.forEach((b) => { uniq[b.id] = b; });

        const dstr = (offset) => {
          const d = new Date(Date.now() - offset * 86400000);
          return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
        };
        const todayStr = dstr(0);
        const nowTs = Date.now();
        const upMax = nowTs + 7 * 24 * 3600000;  // 未来 7×24 小时
        const histMin = nowTs - 72 * 3600000;    // 最近 72 小时
        const histMax = nowTs - 1000;            // 已开始（now-1s 前）
        const toTs = (b) =>
          new Date(`${b.date_text}T${b.start_text}:00`).getTime();

        const items = Object.keys(uniq).map((k) => uniq[k]);
        const upcoming = items.filter((b) => {
          const t = toTs(b);
          return (
            b.status !== 'cancelled' &&
            t > nowTs &&
            t <= upMax
          );
        });
        const today = items
          .filter((b) => b.date_text === todayStr)
          .sort((a, b) => a.start_text.localeCompare(b.start_text));
        const history = items
          .filter((b) => {
            const t = toTs(b);
            return t <= histMax && t >= histMin;
          })
          .sort((a, b) =>
            (b.date_text + b.start_text).localeCompare(a.date_text + a.start_text)
          );   // 倒序：离现在最近的在最上面

        this.setData({
          groups: [
            { key: 'upcoming', label: '即将到来', items: upcoming },
            { key: 'today', label: '今天', items: today },
            { key: 'history', label: '历史', items: history }
          ].filter((x) => x.items.length > 0)   // 空分组不显示标题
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

  noop() {}
});
