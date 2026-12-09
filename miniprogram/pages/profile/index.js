const api = require('../../utils/api.js');
const { clearToken, getToken } = require('../../utils/request.js');
const { loadMedia } = require('../../utils/media.js');

Page({
  data: {
    member: null,
    // 区分「加载中」和「确认未登录」：有 token 时先显示加载中，
    // 避免冷启动时闪现"尚未绑定会员身份"
    loaded: false,
    loadFailed: false,
    isCoach: false,
    // 昵称/性别/姓名/手机/证件自助编辑 '男', '女', '其他'], '护照'],
    // 最近两天的约课（按日期分组）
    recentDays: [],
    // 教练：我的私教预约（按日期分组）
    coachDays: [],
    lastTrainDays: null,
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 4 });
      this.getTabBar().refreshBadge();
    }
    // 本地无令牌：直接确认未登录，不发请求
    if (!getToken()) {
      this.setData({ member: null, loaded: true, loadFailed: false, isCoach: false });
      return;
    }
    // 仅首次加载显示加载占位；切 tab 回来时保留旧内容静默刷新，避免整页跳闪
    if (!this._inited) {
      this.setData({ loaded: false, loadFailed: false });
    }
    this.fetchProfile();
  },

  onPullDownRefresh() {
    Promise.all([this.fetchProfile()]).finally(() => wx.stopPullDownRefresh());
  },

  fetchProfile() {
    api
      .me()
      .then((data) => {
        const member = data.member;
        if (member && member.avatar_url) {
          // 真机上 <image> 直连 http 局域网图片可能不显示，先展示再换本地临时文件
          loadMedia(member.avatar_url, (local) => {
            this.setData({ 'member.avatar_url': local });
          });
        }
        this.setData({
          member,
          isCoach: !!data.is_coach,
          loaded: true,
        });
        this._inited = true;
        this.fetchRecent();
        if (data.is_coach) {
          this.fetchCoachBookings();
        } else {
          this.setData({ coachDays: [] });
        }
      })
      .catch(() => {
        // 请求失败（网络不可达或 401 后令牌被清除）：给出重试入口
        this.setData({ member: null, loaded: true, loadFailed: true, isCoach: false });
        this._inited = true;
      });
  },

  /** 最近两天的约课：今天 + 未来，按日期分组取前两天；并计算距上次训练的天数 */
  fetchRecent() {
    api
      .myBookings()
      .then((data) => {
        const groups = data.groups || [];
        const today = (groups.find((g) => g.key === 'today') || { items: [] }).items;
        const upcoming = (groups.find((g) => g.key === 'upcoming') || { items: [] }).items;
        const history = (groups.find((g) => g.key === 'history') || { items: [] }).items;
        // 只展示开始时间在当前时刻之后、且未被取消的训练
        const nowTs = Date.now();
        const upcomingAll = [...today, ...upcoming].filter((b) => {
          if (b.status === 'cancelled') return false;
          const t = new Date(`${b.date_text}T${b.start_text}:00`).getTime();
          return t > nowTs;
        });
        const byDate = {};
        upcomingAll.forEach((b) => {
          (byDate[b.date_text] = byDate[b.date_text] || []).push(b);
        });
        const recentDays = Object.keys(byDate)
          .sort()
          .slice(0, 2)
          .map((d) => {
            const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
            return { date: d, weekText: `周${week}`, items: byDate[d] };
          });
        // 距上次训练天数：历史记录按时间升序，最后一条即最近一次
        let lastTrainDays = null;
        if (history.length) {
          const last = history[history.length - 1].date;
          const now = new Date();
          const days = Math.floor(
            (now - new Date(`${last}T00:00:00`)) / 86400000
          );
          if (days >= 1) {
            lastTrainDays = days;
          }
        }
        this.setData({ recentDays, lastTrainDays });
      })
      .catch(() => {});
  },

  /** 教练：我的私教预约（今天起 14 天，只展示开始时间在当前时刻之后的，按日期分组） */
  fetchCoachBookings() {
    api
      .coachMine()
      .then((data) => {
        const nowTs = Date.now();
        const byDate = {};
        (data.items || [])
          .filter((b) => new Date(`${b.date}T${b.start_text}:00`).getTime() > nowTs)
          .forEach((b) => {
            (byDate[b.date] = byDate[b.date] || []).push(b);
          });
        // 同一时段同一条艇的私教合并为一张卡片；学员最多展示两个名字，更多以 ... 表示
        var MERGE_MAX = 2;
        var coachDays = Object.keys(byDate)
          .sort()
          .map((d) => {
            const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
            const groups = {};
            byDate[d].forEach((b) => {
              const key = b.time_slot_id + '-' + (b.boat_id || 0);
              (groups[key] = groups[key] || []).push(b);
            });
            const items = Object.keys(groups).map((k) => {
              const g = groups[k];
              const head = g[0];
              const names = [];
              g.forEach((b) => {
                if (b.student_name && names.indexOf(b.student_name) < 0) {
                  names.push(b.student_name);
                }
              });
              const shown =
                names.slice(0, MERGE_MAX).join(' ') +
                (names.length > MERGE_MAX ? ' ...' : '');
              return {
                id: head.id,
                start_text: head.start_text,
                end_text: head.end_text,
                boat_type_name: head.boat_type_name,
                student_name: shown,
                status: head.status,
                status_text: head.status_text
              };
            });
            return { date: d, weekText: `周${week}`, items: items };
          });
        this.setData({ coachDays });
      })
      .catch(() => {});
  },

  /** 头像文件丢失/加载失败：回退默认头像（引用置空即走 👤 分支） */
  onAvatarError() {
    if (this.data.member && this.data.member.avatar_url) {
      this.setData({ 'member.avatar_url': null });
    }
  },

  goEdit() {
    wx.navigateTo({ url: '/pages/profile/edit/index' });
  },

  /** 右侧抽屉菜单：开合与跳转 */
  toggleDrawer() {
    this.setData({ drawerShow: !this.data.drawerShow });
  },

  closeDrawer() {
    this.setData({ drawerShow: false });
  },

  drawerGo(e) {
    this.setData({ drawerShow: false });
    // 历史预约入口：我的约课页按历史模式渲染（仅历史分组）
    if (e.currentTarget.dataset.history) {
      getApp().globalData.bookingHistoryOnly = true;
    }
    wx.navigateTo({ url: e.currentTarget.dataset.url });
  },

  confirmSafety() {
    api.confirmSafety().then(() => {
      wx.showToast({ title: '已确认', icon: 'success' });
      this.fetchProfile();
    });
  },

  goCoachBookings() {
    wx.navigateTo({ url: '/pages/coach/bookings/index' });
  },

  goMyBookings() {
    wx.navigateTo({ url: '/pages/my-bookings/index' });
  },

  goCoach() {
    wx.navigateTo({ url: '/pages/coach/daily/index' });
  },

  goCoachAvailability() {
    wx.navigateTo({ url: '/pages/coach/availability/index' });
  },

  logout() {
    clearToken();
    // 显式退出后不再微信自动登录；手动登录成功时清除该标记
    try {
      wx.setStorageSync('rowing_logged_out', true);
    } catch (e) {
      // ignore
    }
    wx.reLaunch({ url: '/pages/auth/login/index' });
  }
});
