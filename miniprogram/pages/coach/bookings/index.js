const api = require('../../../utils/api.js');
const seatLabel = require('../../../utils/seat.js').seatLabel;

Page({
  data: {
    groups: [],
    loading: true,
    cfmShow: false,
    cfmId: null,
    cfmTitle: '',
    matesShow: false,
    matesText: '',
    mateDateText: '',
    mateTimeText: '',
    mateGroups: [],
    // 左滑抽屉：当前滑开的预约 id（同页只开一个）
    swipeId: null,
    mateBoatText: '',
    mateKindText: '',
    mateTypeText: '',
    mateCoachText: '',
    mateCrewList: []
  },

  onShow() {
    this.fetchList();
  },

  onPullDownRefresh() {
    this.fetchList().finally(() => wx.stopPullDownRefresh());
  },

  fetchList() {
    this.setData({ loading: true });
    api
      .coachMine()
      .then((data) => {
        // 分组规则（手机本地时钟计算）与「我的约课」完全一致：
        //   即将开始：从当前时刻起、未来 7×24 小时内开始的课次（不含已取消）
        //   历史预约：已开始且在最近 72 小时内的课次（含已取消）
        //             + 未来 7×24 小时内已取消的预约（便于回看，倒序）
        const raw = data.items || [];
        const nowTs = Date.now();
        const upMin = nowTs;
        const upMax = nowTs + 7 * 24 * 3600000;
        const histMax = nowTs - 1000;
        const histMin = nowTs - 72 * 3600000;
        const toTs = (b) =>
          new Date(`${b.date}T${b.start_text}:00`).getTime();
        const dayLabel = (d) => {
          const parts = d.split('-');
          const week = '日一二三四五六'[new Date(`${d}T00:00:00`).getDay()];
          return `${Number(parts[1])}月${Number(parts[2])}日 周${week}`;
        };

        const byDate = (list, asc) => {
          const map = {};
          list.forEach((b) => { (map[b.date] = map[b.date] || []).push(b); });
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
          list.forEach((b) => { (map[b.date] = map[b.date] || []).push(b); });
          const dayProx = (d) => Math.min(...map[d].map(prox));
          const days = Object.keys(map).sort((a, b) => dayProx(a) - dayProx(b));
          return days.map((d) => ({
            date: d,
            label: dayLabel(d),
            items: map[d].sort((a, b) => prox(a) - prox(b))
          }));
        };

        const upcoming = raw.filter((b) => {
          const t = toTs(b);
          return b.status !== 'cancelled' && t > upMin && t <= upMax;
        });
        const history = raw.filter((b) => {
          const t = toTs(b);
          if (t <= histMax) return t >= histMin;    // 已开始且在最近 72 小时内（含已取消）
          return b.status === 'cancelled' && t > upMin && t <= upMax;  // 未来 7 天内已取消
        });

        var swipeable = {};
        raw.forEach((b) => {
          if (b.status === 'booked') { swipeable[b.id] = true; }
        });
        this._swipeable = swipeable;
        // 同一时段同一条艇的多个学员合并为一张卡（学员名并列展示）
        const mergeLesson = (list) => {
          const seen = {};
          const out = [];
          list.forEach((b) => {
            var key = b.time_slot_id + '-' + (b.boat_id || 0);
            if (seen[key]) {
              var m = seen[key];
              if (b.student_name && m.student_name &&
                  m.student_name.indexOf(b.student_name) < 0) {
                m.student_name += ' ' + b.student_name;
              }
              m.seat_no = null;   // 合并卡不展示单个学员的座位
              m.seat_label = '';
              return;
            }
            seen[key] = b;
            out.push(b);
          });
          return out;
        };
        const upcomingMerged = mergeLesson(upcoming);
        this.setData({
          swipeId: null,
          groups: [
            { key: 'upcoming', label: '即将开始', count: upcomingMerged.length, days: byDate(upcomingMerged, true) },
            { key: 'history', label: '历史预约', count: history.length, days: byDateProx(history) }
          ].filter((x) => x.days.length > 0)
        });
      })
      .catch((e) => {
        console.error('[coach-bookings] 加载失败:', e);
      })
      .finally(() => this.setData({ loading: false }));
  },

  /** 查看同时段的其他人预约：数据到位后一次性弹出 */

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

    viewMates(e) {
    // 刚结束左滑：本次 tap 是滑动尾随误触，忽略
    if (this._swipeConsumed) { return; }
    // 已有抽屉滑开：点卡片只收起抽屉，不打开弹窗
    if (this.data.swipeId !== null) {
      this.setData({ swipeId: null });
      return;
    }
    const slotId = e.currentTarget.dataset.slot;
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
          mateGroups: info.groups,
          mateBoatText: info.boatText,
          mateKindText: info.kindText,
          mateTypeText: info.typeText,
          mateCoachText: info.coachText,
          mateCrewList: info.crewList
        });
      })
      .catch(() => {
        this.setData({
          matesShow: true,
          mateDateText: dateText,
          mateTimeText: timeText,
          mateGroups: [],
          mateBoatText: boatCode || '未分配', mateKindText: '', mateTypeText: '', mateCoachText: '无',
          mateCrewList: []
        });
      });
  },

  closeMates() {
    this.setData({ matesShow: false });
  },

  onCancel(e) {
    const { id, title } = e.currentTarget.dataset;
    this.setData({ cfmShow: true, cfmId: id, cfmTitle: title });
  },

  cfmCancel() {
    this.setData({ cfmShow: false });
  },

  cfmConfirm() {
    const id = this.data.cfmId;
    this.setData({ cfmShow: false });
    api
      .coachCancel({ booking_ids: [id] })
      .then(() => {
        // 刷新后该课次显示「已取消」徽章，即天然反馈
        this.fetchList();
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
      this.setData({ swipeId: s.id });
    } else if (dx > 0 && this.data.swipeId === s.id) {
      this.setData({ swipeId: null });
    }
  },

  onCardTouchEnd() {
    var self = this;
    // 稍后清除，让 touchend 后紧跟的 tap 仍能被 _swipeConsumed 拦下
    setTimeout(function () { self._swipeConsumed = false; }, 80);
  },

  noop() {}
});
