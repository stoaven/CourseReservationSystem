const api = require('./utils/api.js');

App({
  /** 进入预约编辑状态（我的约课「修改预约」点击即置位，约课页读取） */
  enterBookingEdit(task) { this.globalData.bookingEdit = task; },
  exitBookingEdit() { this.globalData.bookingEdit = null; },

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
