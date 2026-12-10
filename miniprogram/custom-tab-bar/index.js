const api = require('../utils/api.js');
const { getToken } = require('../utils/request.js');

Component({
  data: {
    noBook: false,   // 当前账号无会员角色：约课 tab 置灰不可用
    permitShow: false,
    modifyShow: false,
    modifyTarget: '',
    modifyIndex: 0,
    modifyText: '',
    modifyNoText: '',
    modifyYesText: '',
    selected: 0,
    boardDot: false,
    msgDot: false,
    list: [
      { pagePath: '/pages/board/index', text: '公告板' },
      { pagePath: '/pages/schedule/index', text: '课表' },
      { pagePath: '/pages/booking/index', text: '预约' },
      { pagePath: '/pages/messages/index', text: '消息' },
      { pagePath: '/pages/profile/index', text: '我的' }
    ]
  },

  methods: {
    switchTab(e) {
      const { path, index } = e.currentTarget.dataset;
      // 无会员角色：约课 tab 置灰不可用
      if (path === '/pages/booking/index' && this.data.noBook) {
        this.setData({ permitShow: true });
        return;
      }
      const pages = getCurrentPages();
      const cur = pages[pages.length - 1];
      // 约课页处于修改预约状态：确认后退出修改并切换
      if (
        cur && cur.route === 'pages/booking/index' && cur._editMode &&
        path !== '/pages/booking/index'
      ) {
        // 家族弹窗（组件内渲染）：确认后退出修改并切换
        this.setData({
          modifyShow: true, modifyTarget: path, modifyIndex: index,
          modifyText: '你正在修改预约中，切换 tab 会退出修改',
          modifyNoText: '取消', modifyYesText: '确认'
        });
        return;
      }
      // 约课流程进行中：确认后中断（回到第一步）并切换
      if (
        cur && cur.route === 'pages/booking/index' &&
        typeof cur.bookingFlowActive === 'function' && cur.bookingFlowActive() &&
        path !== '/pages/booking/index'
      ) {
        this.setData({
          modifyShow: true, modifyTarget: path, modifyIndex: index,
          modifyText: '你正在约课中，切换 tab 会中断本次约课',
          modifyNoText: '取消', modifyYesText: '确认'
        });
        return;
      }
      wx.switchTab({ url: path });
      this.setData({ selected: index });
    },

    noop() {},

    /** 关闭无权限提示弹窗 */
    permitClose() {
      this.setData({ permitShow: false });
    },

    /** 继续修改/约课：关闭弹窗，留在约课页 */
    tapModifyNo() {
      this.setData({ modifyShow: false });
    },

    /** 退出修改/中断约课：清对应状态并切到目标 tab */
    tapModifyYes() {
      const pages = getCurrentPages();
      const cur = pages[pages.length - 1];
      if (cur && cur.route === 'pages/booking/index') {
        if (cur._editMode) {
          // 退出修改：与中断约课清得一样干净。先退出编辑态（清编辑任务、
          // 被修改的预约编号、日期回默认），再走同一个重置（回第一步、清空已选）。
          // 两个函数都由约课页提供；若不存在则不动编辑标记，交给页面隐藏时的退出逻辑
          if (typeof cur.exitEditMode === 'function') { cur.exitEditMode(); }
          if (typeof cur.resetBookingFlow === 'function') { cur.resetBookingFlow(); }
        } else if (typeof cur.resetBookingFlow === 'function') {
          cur.resetBookingFlow();   // 中断后从第一步重新约课
        }
      }
      this.setData({ modifyShow: false });
      wx.switchTab({ url: this.data.modifyTarget });
      this.setData({ selected: this.data.modifyIndex });
    },

    /** 同步角色状态：无会员角色时约课 tab 置灰（随各页 onShow 刷新） */
    refreshRole() {
      var m = getApp().globalData.member;
      var noBook = !!(m && (m.role_bits & 1) === 0);
      if (this.data.noBook !== noBook) {
        this.setData({ noBook: noBook });
      }
    },

    /** 公告板/消息有未读时亮小红点（每个 tab 页 onShow 及已读动作后调用） */
    refreshBadge() {
      this.refreshRole();
      if (!getToken()) {
        if (this.data.boardDot || this.data.msgDot) {
          this.setData({ boardDot: false, msgDot: false });
        }
        return;
      }
      api
        .announcementsUnread()
        .then((d) => this.setData({ boardDot: (d.unread || 0) > 0 }))
        .catch(() => {});
      api
        .unreadCount()
        .then((d) => this.setData({ msgDot: (d.unread || 0) > 0 }))
        .catch(() => {});
    }
  }
});
