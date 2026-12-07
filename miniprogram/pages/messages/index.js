const api = require('../../utils/api.js');

Page({
  data: {
    noticeShow: false,
    noticeBody: '',
    list: [],
    loading: true,
    unread: 0,
    // 左滑抽屉：当前滑开的消息 id（同页只开一个）
    swipeId: null
  },

  onShow() {
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().setData({ selected: 3 });
      this.getTabBar().refreshBadge();
    }
    this.fetchList();
    this.fetchImportantNotices();
  },

  onPullDownRefresh() {
    this.fetchImportantNotices();  // 下拉刷新同时重新检查未读的取消/改约提醒
    this.fetchList().finally(() => wx.stopPullDownRefresh());
  },

  fetchList() {
    // 仅首次加载显示加载占位；切 tab 回来时保留旧内容静默刷新，避免整页跳闪
    if (!this._inited) { this.setData({ loading: true }); }
    return api
      .messages({ limit: 100 })
      .then((data) => {
        this.setData({ list: data.items || [], unread: data.unread || 0 });
      })
      .catch(() => {})
      .finally(() => {
        this._inited = true;
        this.setData({ loading: false });
      });
  },

  onTap(e) {
    const index = e.currentTarget.dataset.index;
    const item = this.data.list[index];
    if (!item) return;
    if (!item.read_at) {
      api.readMessage(item.id).catch(() => {});
      this.setData({ [`list[${index}].read_at`]: new Date().toISOString() });
      this.setData({ unread: Math.max(0, this.data.unread - 1) });
      if (typeof this.getTabBar === 'function' && this.getTabBar()) {
        this.getTabBar().refreshBadge();
      }
    }
    if (item.type === 'reschedule_offer' && item.ref_id) {
      wx.navigateTo({ url: '/pages/booking/index?reschedule=1' });
    }
  },

  /** 未读的取消/改约消息：在消息页逐条弹窗提醒（每条记录单独提醒一次） */
  fetchImportantNotices() {
    const { getToken } = require('../../utils/request.js');
    if (!getToken()) return;
    if (this.data.noticeShow) return;  // 已有提醒在展示，关闭后接续
    api
      .messages({ limit: 50 })
      .then((data) => {
        const items = (data.items || []).filter(
          (m) => !m.read_at && (m.type === 'booking_cancelled' || m.type === 'reschedule_offer')
        );
        if (!items.length) return;
        this._pendingNotices = items;
        this.tryShowNotices();
      })
      .catch(() => {});
  },

  tryShowNotices() {
    if (this.data.noticeShow) return;
    const items = this._pendingNotices || [];
    if (!items.length) return;
    const first = items[0];
    this._pendingNotices = items.slice(1);
    this._noticeId = first.id;
    this.setData({ noticeShow: true, noticeBody: first.body });
  },

  closeNotice() {
    const id = this._noticeId;
    this.setData({ noticeShow: false, noticeBody: '' });
    this._noticeId = null;
    if (id) {
      api.readMessage(id).catch(() => {});
    }
    // 关闭一条后接着弹下一条
    this.tryShowNotices();
    if (typeof this.getTabBar === 'function' && this.getTabBar()) {
      this.getTabBar().refreshBadge();
    }
  },

  noop() {},

  readAll() {
    api
      .readAllMessages()
      .then(() => {
        wx.showToast({ title: '已全部标为已读', icon: 'success' });
        this.fetchList();
      })
      .catch(() => {});
  },

  /** 左滑抽屉：横滑意图识别，纵向滑动交还页面滚动 */
  onTouchStart(e) {
    this._swipe = {
      x: e.touches[0].clientX,
      y: e.touches[0].clientY,
      axis: '',
      id: Number(e.currentTarget.dataset.slot)
    };
    this._swipeConsumed = false;
  },

  onTouchMove(e) {
    var s = this._swipe;
    if (!s || s.axis === 'v') return;
    var dx = e.touches[0].clientX - s.x;
    var dy = e.touches[0].clientY - s.y;
    if (!s.axis) {
      if (Math.abs(dx) < 12 && Math.abs(dy) < 12) return;
      s.axis = Math.abs(dx) > Math.abs(dy) ? 'h' : 'v';
      if (s.axis === 'h') { this._swipeConsumed = true; }
    }
    if (s.axis !== 'h') return;
    if (dx < 0 && this.data.swipeId !== s.id) {
      this.setData({ swipeId: s.id });
    } else if (dx > 0 && this.data.swipeId === s.id) {
      this.setData({ swipeId: null });
    }
  },

  onTouchEnd() {
    var self = this;
    setTimeout(function () { self._swipeConsumed = false; }, 80);
  },

  /** 删除消息：仅删本人消息，成功后本地移除并刷新未读数 */
  onDelete(e) {
    var id = Number(e.currentTarget.dataset.id);
    var self = this;
    api.deleteMessage(id).then(() => {
      var rest = self.data.list.filter((m) => m.id !== id);
      var unread = rest.filter((m) => !m.read_at).length;
      self.setData({ list: rest, unread: unread, swipeId: null });
      if (typeof self.getTabBar === 'function' && self.getTabBar()) {
        self.getTabBar().refreshBadge();
      }
    }).catch(() => {});
  }
});