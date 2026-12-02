Component({
  data: {
    selected: 0,
    list: [
      { pagePath: '/pages/board/index', text: '公告板' },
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
    }
  }
});
