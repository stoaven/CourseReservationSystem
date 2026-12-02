const api = require('./utils/api.js');

App({
  globalData: {
    member: null,
    isCoach: false
  },

  onLaunch() {
    this.loadSession();
  },

  /** 拉取当前登录会员信息，失败时静默忽略（未登录是正常状态） */
  loadSession() {
    api
      .me({ silent: true })
      .then((data) => {
        this.globalData.member = data.member;
        this.globalData.isCoach = !!data.is_coach;
      })
      .catch(() => {
        this.globalData.member = null;
        this.globalData.isCoach = false;
      });
  }
});
