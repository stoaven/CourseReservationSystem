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
      const leavingBooking =
        cur && cur.route === 'pages/booking/index' && path !== '/pages/booking/index';
      if (leavingBooking) {
        const wasEdit = !!cur._editMode;
        const active =
          wasEdit ||
          (typeof cur.bookingFlowActive === 'function' && cur.bookingFlowActive());
        // 提交阶段：确认弹窗（预约信息/修改预约）已打开，或请求正在提交中。
        // 弹提示等用户决定——确认（先清状态再切换）/ 取消（留在弹窗，可继续提交）
        if (active && (cur.data.confirmShow || cur.data.submitting)) {
          this.setData({
            modifyShow: true, modifyTarget: path, modifyIndex: index,
            modifyText: wasEdit
              ? (cur.data.submitting
                ? '修改正在提交中，切换 tab 会离开本页'
                : '修改内容尚未提交，切换 tab 会离开本页')
              : (cur.data.submitting
                ? '预约正在提交中，切换 tab 会离开本页'
                : '预约信息尚未提交，切换 tab 会离开本页'),
            modifyNoText: '取消', modifyYesText: '确认'
          });
          return;
        }
        // 预约/修改进行中（未在提交）：不弹提示，先清状态
        if (active) this.clearBookingState(cur, wasEdit);
      }
      // 再跳转到目标 tab
      wx.switchTab({ url: path });
      this.setData({ selected: index });
    },

    /** 清空约课页进行中的预约/修改：先退出编辑态，再走同一个重置（回第一步、清空已选） */
    clearBookingState(cur, wasEdit) {
      if (wasEdit && typeof cur.exitEditMode === 'function') { cur.exitEditMode(); }
      if (typeof cur.resetBookingFlow === 'function') { cur.resetBookingFlow(); }
      cur._needResync = false;   // 已完整重置，回到预约页不必再重建日期和时段
    },

    noop() {},

    /** 关闭无权限提示弹窗 */
    permitClose() {
      this.setData({ permitShow: false });
    },

    /** 提交阶段选择留下：关闭提示，确认弹窗/提交保持原样 */
    tapModifyNo() {
      this.setData({ modifyShow: false });
    },

    /** 提交中确认离开：先清状态，再切到目标 tab */
    tapModifyYes() {
      const pages = getCurrentPages();
      const cur = pages[pages.length - 1];
      if (cur && cur.route === 'pages/booking/index') {
        this.clearBookingState(cur, !!cur._editMode);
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
