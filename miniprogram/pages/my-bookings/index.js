const api = require('../../utils/api.js');
const seatLabel = require('../../utils/seat.js').seatLabel;

Page({
  data: {
    groups: [],
    loading: true,
    cfmShow: false,
    crewShow: false,
    crewItems: [],
    crewId: null,
    crewTitle: '',
    cfmId: null,
    cfmTitle: '',
    matesShow: false,
    mateCtx: null,
    matesText: '',
    mateDateText: '',
    mateTimeText: '',
    matesList: [],
    mateGroups: [],
    mateBoatText: '',
    mateKindText: '',
    mateTypeText: '',
    mateCoachText: '',
    mateCrewList: [],
    // 左滑抽屉：当前滑开的预约 id（同页只开一个）
    swipeId: null
  },

  onLoad() {
    // 抽屉「历史预约」入口：仅渲染历史分组，标题同步改为「历史预约」
    var hist = getApp().globalData.bookingHistoryOnly;
    getApp().globalData.bookingHistoryOnly = null;
    if (hist) {
      this._historyOnly = true;
      this.setData({ historyOnly: true });
      wx.setNavigationBarTitle({ title: '历史预约' });
    }
  },

  onShow() {
    this.fetchList();
  },

  onPullDownRefresh() {
    wx.stopPullDownRefresh();      // 立即回弹
    this.fetchList({ silent: true });   // 数据就绪后原位刷新（不闪空白）
  },


  /** 同场伙伴：按艇分组的行数据（每行最多 3 个名字，教练附后） */
  /** 同船伙伴：教练行 + 船员行文案（只取所点预约那条艇） */
  buildMateGroups(data, boatId, boatCode, typeName) {
    const groups = (data.groups || []).filter((g) => !boatId || g.boat_id === boatId);
    var boatText = boatCode || '未分配';
    var kindText = '';
    var typeText = '';
    var coachText = '无';
    var crewList = [];
    if (groups.length) {
      var g = groups[0];
      kindText = g.kind_text;
      typeText = typeName ? typeName + ' · ' + g.boat_type_code : g.boat_type_code;
      coachText = g.coach_name ? (g.coach_is_me ? '我' : g.coach_name) : '无';
      const crew = (g.names || []).map((n) => {
        var text;
        if (n.is_me) {
          text = n.is_captain ? '*我' : '我';
        } else {
          var nick = n.nickname || n.name;
          text = n.is_captain ? '*' + nick : nick;
        }
        if (n.seat_no) { text = text + ' · ' + seatLabel(n.seat_no, g.boat_type_code); }
        return { seat: Number(n.seat_no) || 0, text: text };
      });
      // 按位次从大到小展示（无座位号的排最后），一行一个
      crew.sort((a, b) => b.seat - a.seat);
      crewList = crew;
      // 教练单独一行：教练昵称 · F / 教练昵称 · 座位号；F 位排最下面
      if (g.coach_name && g.coach_position) {
        var isFollow = String(g.coach_position) === 'follow';
        var cpos = isFollow ? 'F' : seatLabel(g.coach_position, g.boat_type_code);
        crewList.push({
          seat: isFollow ? -1 : Number(g.coach_position),
          text: g.coach_name + ' · ' + cpos
        });
        crewList.sort((a, b) => b.seat - a.seat);
      }
    }
    return { groups: groups, boatText: boatText, kindText: kindText, typeText: typeText, coachText: coachText, crewList: crewList };
  },

  fetchList(opts) {
    var silent = !!(opts && opts.silent);
    if (!silent) {
      this.setData({ loading: true });
    }
    return api
      .myBookings({ limit: 200 })
      .then((data) => {
        // 分组规则（手机本地时钟计算）：两大组内再按日期分块
        //   即将开始：从当前时刻起、未来 7×24 小时内开始的课次（不含已取消）
        //   历史预约：已开始且在最近 72 小时内的课次（不含已取消——取消的预约不再展示）
        const raw = data.groups || [];
        const uniq = {};
        raw.forEach((x) => {
          (x.items || []).forEach((b) => { uniq[b.id] = b; });
        });
        const items = Object.keys(uniq).map((k) => uniq[k]);
        // 可左滑的卡片：已预约即可滑（过截止滑出后点击弹原因提示）
        var swipeable = {};
        items.forEach((b) => {
          if (b.status === 'booked') { swipeable[b.id] = true; }
        });
        items.forEach((b) => {
          b.seat_label = b.seat_no ? seatLabel(b.seat_no, b.boat_type_code) : '';
        });
        this._swipeable = swipeable;


        const nowTs = Date.now();
        const upMin = nowTs;
        const upMax = nowTs + 7 * 24 * 3600000;
        const histMax = nowTs - 1000;            // 已开始（now-1s 前）
        const histMin = nowTs - 72 * 3600000;    // 最近 72 小时
        const toTs = (b) =>
          new Date(`${b.date_text}T${b.start_text}:00`).getTime();
        const dayLabel = (d) => {
          const parts = d.split('-');
          const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
          return `${Number(parts[1])}月${Number(parts[2])}日 周${week}`;
        };

        const byDate = (list, asc) => {
          const map = {};
          list.forEach((b) => { (map[b.date_text] = map[b.date_text] || []).push(b); });
          const days = Object.keys(map)
            .sort((a, b) => (asc ? a.localeCompare(b) : b.localeCompare(a)));
          return days.map((d) => ({
            date: d,
            label: dayLabel(d),
            items: map[d].sort((a, b) =>
              asc
                ? a.start_text.localeCompare(b.start_text)
                : b.start_text.localeCompare(a.start_text)
            )
          }));
        };

        // 历史预约排序：离现在近的先展现（条目与日期块都按 |Δt| 升序）
        const prox = (b) => Math.abs(toTs(b) - nowTs);
        const byDateProx = (list) => {
          const map = {};
          list.forEach((b) => { (map[b.date_text] = map[b.date_text] || []).push(b); });
          const dayProx = (d) => Math.min(...map[d].map(prox));
          const days = Object.keys(map).sort((a, b) => dayProx(a) - dayProx(b));
          return days.map((d) => ({
            date: d,
            label: dayLabel(d),
            items: map[d].sort((a, b) => prox(a) - prox(b))
          }));
        };

        const upcoming = items.filter((b) => {
          const t = toTs(b);
          return b.status !== 'cancelled' && t > upMin && t <= upMax;
        });
        // 已取消的预约不展示（含原本为回看而保留的「未来 7 天内已取消」）
        const history = items.filter((b) => {
          const t = toTs(b);
          return b.status !== 'cancelled' && t <= histMax && t >= histMin;
        });

        this.setData({
          swipeId: null,   // 刷新后抽屉全部收起
          groups: [
            { key: 'upcoming', label: '即将开始', count: upcoming.length, days: byDate(upcoming, true) },
            { key: 'history', label: '历史预约', count: history.length, days: byDateProx(history) }
          ]
            // 历史入口只看历史分组；普通入口只看即将开始（历史移到抽屉菜单）
            .filter((x) => (this._historyOnly ? x.key === 'history' : x.key === 'upcoming'))
            .filter((x) => x.days.length > 0)
        });
      })
      .catch((e) => {
        console.error('[my-bookings] 加载失败:', e);
      })
      .finally(() => {
        this._withMateText();
        if (!silent) {
          this.setData({ loading: false });
        }
      });
  },

  /** 修改预约：点击即进入全局编辑状态并跳转约课页 */
  /** 修改预约：艇长先弹成员选择（勾选一起迁移的成员）；普通成员直接进入 */
  onEdit(e) {
    const d = e.currentTarget.dataset;
    const base = {
      id: d.id,
      date: d.date,
      time_slot_id: Number(d.slot),
      kind: d.kind,
      boat_type_id: Number(d.type),
      coach_id: d.coach ? Number(d.coach) : null,
      boat_id: d.boat ? Number(d.boat) : null,
      seat_no: d.seat ? Number(d.seat) : null,
      coach_position: d.position || null,
      captain: d.captain === 1 || d.captain === '1'
    };
    if (d.captain !== 1 && d.captain !== '1') {
      this._enterEdit(base, []);
      return;
    }
    api
      .crew(d.id)
      .then((data) => {
        const items = [];
        (data.items || []).forEach((it) => {
          items.push({
            booking_id: it.booking_id,
            nickname: it.nickname,
            seat_no: it.seat_no,
            seat_label: it.seat_label,
            is_me: it.is_me,
            is_captain: it.is_captain,
            is_coach: it.is_coach === true,
            cancellable: it.cancellable,
            reason: it.reason,
            checked: it.is_me === true && !!it.cancellable   // 默认勾选艇长自己
          });
        });
        this.setData({
          editShow: true,
          editItems: items,
          editTitle: d.title,
          editBase: base
        });
      })
      .catch(() => {
        this._enterEdit(base, []);   // 名单拉取失败：退化为仅自己
      });
  },

  toggleEditMember(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.editItems[index];
    if (!item || !item.cancellable) {
      if (item && item.reason) {
        this.setData({ lockShow: true, lockMsg: item.reason });
      }
      return;
    }
    this.setData({ ['editItems[' + index + '].checked']: !item.checked });
  },

  closeEdit() {
    this.setData({ editShow: false });
  },

  /** 确认：带着勾选成员跳转修改流程 */
  editConfirm() {
    const ids = [];
    const crew = [];
    var crewCoach = false;   // 教练是否随迁（勾选=随迁，不勾=留守原艇）
    var crewSelf = true;     // 发起人是否随迁（默认勾选，可取消=预约留守）
    this.data.editItems.forEach((it) => {
      if (it.is_me) { crewSelf = it.checked === true; }
      if (it.is_coach) { crewCoach = it.checked === true; return; }
      if (it.checked) {
        ids.push(it.booking_id);
        crew.push({ booking_id: it.booking_id, nickname: it.nickname, seat_no: it.seat_no });
      }
    });
    if (ids.length === 0) {
      this.setData({ lockShow: true, lockMsg: '请先勾选要一起迁移的成员' });
      return;
    }
    const base = this.data.editBase || {};
    // 确认修改：成员选择弹窗与训练详情弹窗一起关闭，跳转修改流程
    this.setData({ editShow: false, matesShow: false });
    this._enterEdit(base, ids, crew, crewCoach, crewSelf);
  },

  _enterEdit(base, ids, crew, crewCoach, crewSelf) {
    this.setData({ matesShow: false });   // 跳转修改流程：详情弹窗随所有入口统一关闭
    getApp().enterBookingEdit(
      Object.assign({}, base, {
        memberBookingIds: ids,
        crew: crew || [],
        crewCoach: crewCoach !== false,   // 教练是否随迁（默认随迁）
        selfMigrating: crewSelf !== false // 发起人是否随迁（默认随迁）
      })
    );
    wx.switchTab({
      url: '/pages/booking/index',
      fail: function (err) { console.error('[rowing] 跳转约课页失败:', err && err.errMsg); }
    });
  },

  /** 同艇伙伴列表 → 展示文案（供 wxml 直接使用） */
  _withMateText() {
    const groups = this.data.groups || [];
    groups.forEach((g) => {
      (g.days || []).forEach((d) => {
        (d.items || []).forEach((b) => {
          b.boat_mates_text = (b.boat_mates || []).join("、");
        });
      });
    });
    this.setData({ groups });
  },

  /** 卡片「取消预约」：艇长弹船员名单勾选，普通成员弹确认 */
  onCardCancel(e) {
    const d = e.currentTarget.dataset;
    const id = d.id;
    const title = d.title;
    if (d.captain === 1 || d.captain === '1') {
      api
        .crew(id)
        .then((data) => {
          const items = [];
          (data.items || []).forEach((it) => {
            if (it.is_coach) { return; }   // 教练不是预约行，不进取消名单
            items.push({
              booking_id: it.booking_id,
              nickname: it.nickname,
              seat_no: it.seat_no,
              seat_label: it.seat_label,
              is_me: it.is_me,
              is_captain: it.is_captain,
              cancellable: it.cancellable,
              reason: it.reason,
              // 默认勾选艇长自己（可取消时）
              checked: it.is_me === true && !!it.cancellable
            });
          });
          // 无任何可取消成员（如整组已过截止）：不弹勾选框，直接提示原因
          var anyCancellable = items.some((it) => it.cancellable);
          if (!anyCancellable) {
            var reason = (items[0] && items[0].reason) || '该预约当前不可取消';
            this.setData({ lockShow: true, lockMsg: reason, crewId: id, crewTitle: title });
            return;
          }
          this.setData({ crewShow: true, crewItems: items, crewId: id, crewTitle: title });
        })
        .catch(() => {
          wx.showToast({ title: '获取船员名单失败', icon: 'none' });
        });
      return;
    }
    this.setData({ cfmShow: true, cfmId: id, cfmTitle: title });
  },

  /** 勾选/取消勾选船员（不可取消的置灰项不可勾） */
  toggleCrew(e) {
    const index = Number(e.currentTarget.dataset.index);
    const item = this.data.crewItems[index];
    if (!item || !item.cancellable) {
      if (item && item.reason) {
        this.setData({ lockShow: true, lockMsg: item.reason });
      }
      return;
    }
    const key = 'crewItems[' + index + '].checked';
    const patch = {};
    patch[key] = !item.checked;
    this.setData(patch);
  },

  crewCancel() {
    this.setData({ crewShow: false });
  },

  /** 艇长确认：勾选的成员逐一取消（后端会包含操作者自己的预约） */
  crewConfirm() {
    const ids = [];
    this.data.crewItems.forEach((it) => {
      if (it.checked) { ids.push(it.booking_id); }
    });
    if (ids.length === 0) {
      this.setData({ lockShow: true, lockMsg: '请先勾选要取消的成员' });
      return;
    }
    this.setData({ crewShow: false, matesShow: false });
    api
      .cancelBooking(this.data.crewId, '艇长代为取消', ids)
      .then(() => {
        this.fetchList({ silent: true });   // 原位刷新，避免 loading 态闪屏
      })
      .catch((err) => {
        this.setData({
          lockShow: true,
          lockMsg: (err && err.message) || '取消失败，请稍后重试'
        });
      });
  },

  cfmCancel() {
    this.setData({ cfmShow: false });
  },

  cfmConfirm() {
    const id = this.data.cfmId;
    this.setData({ cfmShow: false, matesShow: false });
    api
      .cancelBooking(id, '会员主动取消')
      .then(() => {
        // 静默刷新：列表原位更新，该课次显示「已取消」徽章，即天然反馈
        this.fetchList({ silent: true });
      })
      .catch((err) => {
        wx.showModal({
          title: '取消失败',
          content: (err && err.message) || '请稍后重试',
          showCancel: false,
          confirmText: '知道了'
        });
      });
  },

  /** 查看同时段的其他人预约：数据到位后一次性弹出，避免先闪"暂无" */
  viewMates(e) {
    // 刚结束左滑：本次 tap 是滑动尾随误触，忽略
    if (this._swipeConsumed) { return; }
    // 已有抽屉滑开：点卡片只收起抽屉，不打开弹窗
    if (this.data.swipeId !== null) {
      this.setData({ swipeId: null });
      return;
    }
    var d0 = e.currentTarget.dataset;
    // 训练详情弹窗底部「修改/取消」所需上下文（与抽屉按钮同构）
    var status = d0.bstatus;
    var cancancel = d0.bcancancel === 1 || d0.bcancancel === '1';
    var ctx = {
      id: d0.id,
      captain: d0.bcaptain,
      cancancel: cancancel,
      date: d0.bdate,
      slot: d0.slot,
      kind: d0.bkind,
      type: d0.btype,
      coach: d0.bcoach,
      boat: d0.boat,
      seat: d0.bseat,
      position: d0.bposition,
      hint: d0.bhint || '',
      title: d0.text || d0.date + ' ' + d0.time,
      status: status,
      canEdit: status === 'booked' && cancancel,
      // 不可取消（课次已开始的历史预约、距开始不足取消截止）时不展示「取消预约」：
      // 此前是置灰按钮，点击只会弹提示
      canCancel: status === 'booked' && cancancel
    };
    const slotId = d0.slot;
    const dateText = e.currentTarget.dataset.date;
    const timeText = e.currentTarget.dataset.time;
    const boatId = e.currentTarget.dataset.boat;
    api
      .slotMates(slotId)
      .then((data) => {
        var info = this.buildMateGroups(
          data,
          boatId ? Number(boatId) : null,
          e.currentTarget.dataset.boatcode,
          e.currentTarget.dataset.typename
        );
        this.setData({
          matesShow: true,
          mateDateText: dateText,
          mateTimeText: timeText,
          mateCtx: ctx,
          mateGroups: info.groups,
          mateBoatText: info.boatText,
          mateKindText: info.kindText,
          mateTypeText: info.typeText,
          mateCoachText: info.coachText,
          mateCrewList: info.crewList
        });
      })
      .catch(() => {
        // 接口失败也一次性展示（空列表态）
        this.setData({
          matesShow: true,
          mateDateText: dateText,
          mateTimeText: timeText,
          mateCtx: ctx,
          mateGroups: [],
          mateBoatText: boatCode || '未分配', mateKindText: '', mateTypeText: '', mateCoachText: '无',
          mateCrewList: []
        });
      });
  },

  closeMates() {
    this.setData({ matesShow: false });
  },

  /** 训练详情弹窗「修改」：与抽屉修改同功能（带预约信息进入修改流程） */
  matesEdit() {
    var ctx = this.data.mateCtx;
    if (!ctx || !ctx.canEdit) return;
    // 详情弹窗保持打开：成员选择弹窗在上层展示
    this.onEdit({ currentTarget: { dataset: {
      id: ctx.id,
      captain: ctx.captain,
      date: ctx.date,
      slot: ctx.slot,
      kind: ctx.kind,
      type: ctx.type,
      coach: ctx.coach,
      boat: ctx.boat,
      seat: ctx.seat,
      position: ctx.position
    } } });
  },

  /** 训练详情弹窗「取消」：与抽屉取消同功能（艇长弹勾选，成员弹确认） */
  matesCancel() {
    var ctx = this.data.mateCtx;
    if (!ctx || !ctx.canCancel) return;
    // 详情弹窗保持打开：确认取消时与取消弹窗一起关闭
    this.onCardCancel({ currentTarget: { dataset: {
      id: ctx.id,
      title: ctx.title,
      captain: ctx.captain,
      cancancel: ctx.cancancel ? 1 : 0,
      hint: ctx.hint
    } } });
  },

  /** 左滑抽屉：横滑意图识别，纵向滑动交还页面滚动 */
  onCardTouchStart(e) {
    this._swipe = {
      x: e.touches[0].clientX,
      y: e.touches[0].clientY,
      axis: '',
      id: Number(e.currentTarget.dataset.id)
    };
    this._swipeConsumed = false;
  },

  onCardTouchMove(e) {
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
    if (dx < 0 && this.data.swipeId !== s.id &&
        this._swipeable && this._swipeable[s.id]) {
      this.setData({ swipeId: s.id });   // 滑开本卡（同页只开一个）
    } else if (dx > 0 && this.data.swipeId === s.id) {
      this.setData({ swipeId: null });   // 右滑收起
    }
  },

  onCardTouchEnd() {
    var self = this;
    // 稍后清除，让 touchend 后紧跟的 tap 仍能被 _swipeConsumed 拦下
    setTimeout(function () { self._swipeConsumed = false; }, 80);
  },

  /** 关闭取消受限原因弹窗：同时收起左滑抽屉 */
  closeLock() {
    this.setData({ lockShow: false, lockMsg: '', swipeId: null });
  },

  noop() {}
});
