const api = require('../utils/api.js');
const { getToken } = require('../utils/request.js');

Component({
  data: {
    selected: 0,
    boardDot: false,
    msgDot: false,
    list: [
      { pagePath: '/pages/board/index', text: '公告板' },
      { pagePath: '/pages/schedule/index', text: '课表' },
      { pagePath: '/pages/booking/index', text: '约课' },
      { pagePath: '/pages/messages/index', text: '消息' },
      { pagePath: '/pages/profile/index', text: '我的' }
    ]
  },

  methods: {
    switchTab(e) {
      const { path, index } = e.currentTarget.dataset;
      // 约课页处于修改预约状态：确认后退出修改并切换
      const pages = getCurrentPages();
      const cur = pages[pages.length - 1];
      if (
        cur && cur.route === 'pages/booking/index' && cur._editMode &&
        path !== '/pages/booking/index'
      ) {
        wx.showModal({
          title: '提示',
          content: '你正在修改预约中，切换 tab 会退出修改',
          confirmText: '退出修改',
          cancelText: '继续修改',
          success: (r) => {
            if (r.confirm) {
              cur._editMode = false;
              cur._editTask = null;
              cur._needResync = true;   // 回到约课页时完整重同步日期与时段
              getApp().exitBookingEdit();
              wx.switchTab({ url: path });
              this.setData({ selected: index });
            }
          }
        });
        return;
      }
      wx.switchTab({ url: path });
      this.setData({ selected: index });
    },

    /** 公告板/消息有未读时亮小红点（每个 tab 页 onShow 及已读动作后调用） */
    refreshBadge() {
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
