const api = require('../../utils/api.js');
const { getToken } = require('../../utils/request.js');

/** 安全须知正文（确认前强制弹出） */
const SAFETY_NOTICE = [
  '参加水上活动前，请确认：',
  '一、本人身体健康，无心脏病、高血压等不适宜水上运动的疾病，不具备相关健康条件的，不得预约下水；',
  '二、下水必须全程穿着救生衣，不得中途脱卸；',
  '三、了解基本落水自救常识，全程服从教练与工作人员指挥；',
  '四、雷雨、大风等恶劣天气或身体不适时，主动停止下水；',
  '五、代他人预约的，应当确认实际下水人员同样满足上述条件。',
  '',
  '请如实评估自身情况。确认即视为已知悉并承诺遵守以上安全要求。'
].join('\n');

Page({
  data: {
    list: [],
    loading: true,
    showAlert: false,
    alertItem: null,
    // 安全须知强制确认层
    showSafety: false,
    safetyNotice: SAFETY_NOTICE,
    confirmingSafety: false
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 0 });
      this.getTabBar().refreshBadge();
    }
    this.fetchList();
    this.checkSafetyNotice();
  },

  onPullDownRefresh() {
    this.fetchList().finally(() => wx.stopPullDownRefresh());
  },

  fetchList() {
    // 仅首次加载显示加载占位；切 tab 回来时保留旧内容静默刷新，避免整页跳闪
    if (!this._inited) { this.setData({ loading: true }); }
    return api
      .announcements({ limit: 50 })
      .then((data) => {
        const list = data.items || [];
        this.setData({ list });
        this.checkStrongAlert(list);
      })
      .catch(() => {})
      .finally(() => {
        this._inited = true;
        this.setData({ loading: false });
      });
  },

  /** 强提醒公告：登录后以覆盖层提示一次（安全须知层优先） */
  checkStrongAlert(list) {
    if (!getToken()) return;
    if (this.data.showSafety) return;
    const item = (list || []).find((a) => a.strong_alert && !a.read_at);
    if (item) {
      this.setData({ showAlert: true, alertItem: item });
    }
  },

  closeAlert() {
    const item = this.data.alertItem;
    this.setData({ showAlert: false, alertItem: null });
    if (item) {
      api.readAnnouncement(item.id).catch(() => {});
    }
    this.refreshTabBadge();
  },

  /** 登录后未确认安全须知 → 强制弹出，确认前不可关闭 */
  checkSafetyNotice() {
    if (!getToken()) return;
    const app = getApp();
    const member = app.globalData.member;
    if (member && member.safety_confirmed === false) {
      this.setData({ showSafety: true });
      return;
    }
    // globalData 尚未就绪（冷启动异步加载中），拉一次最新资料再判断
    api
      .me({ silent: true })
      .then((data) => {
        app.globalData.member = data.member;
        app.globalData.isCoach = !!data.is_coach;
        if (data.member && data.member.safety_confirmed === false) {
          this.setData({ showSafety: true });
        }
      })
      .catch(() => {});
  },

  confirmSafety() {
    if (this.data.confirmingSafety) return;
    this.setData({ confirmingSafety: true });
    api
      .confirmSafety()
      .then(() => {
        const app = getApp();
        if (app.globalData.member) {
          app.globalData.member.safety_confirmed = true;
        }
        // 确认层收起即是反馈，不再弹提示
        this.setData({ showSafety: false });
      })
      .catch(() => {})
      .finally(() => this.setData({ confirmingSafety: false }));
  },

  /** 阻止冒泡的空操作（弹层内容区点击不落到遮罩上） */
  noop() {},

  /** 刷新 tabBar 红点（公告板/消息未读） */
  refreshTabBadge() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().refreshBadge();
    }
  },

  onTapItem(e) {
    const item = this.data.list[e.currentTarget.dataset.index];
    if (item && !item.read_at) {
      api.readAnnouncement(item.id).catch(() => {});
      this.setData({ [`list[${e.currentTarget.dataset.index}].read_at`]: new Date().toISOString() });
      this.refreshTabBadge();
    }
  }
});
