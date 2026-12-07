const api = require('../utils/api.js');
const { getToken } = require('../utils/request.js');

Component({
  data: {
    selected: 0,
    boardDot: false,
    msgDot: false,
    list: [
      { pagePath: '/pages/board/index', text: '公告板' },
      { pagePath: '/pages/coach/daily/index', text: '今日预约' },
      { pagePath: '/pages/booking/index', text: '约课' },
      { pagePath: '/pages/messages/index', text: '消息' },
      { pagePath: '/pages/profile/index', text: '我的' }
    ]
  },

  methods: {
    switchTab(e) {
      const { path, index } = e.currentTarget.dataset;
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
