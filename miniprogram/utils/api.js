/**
 * 接口定义集中管理。
 */
const { get, post, del, getBaseUrl, getToken } = require('./request.js');

const api = {
  // 运维
  health: () => get('/health', {}, { silent: true }),

  // 账号
  me: (opts) => get('/api/members/me', {}, opts),
  login: (code, phone, password) =>
    post(
      '/api/auth/login',
      {
        code,
        ...(phone ? { phone } : {}),
        ...(password ? { password } : {})
      },
      { silent: true }
    ),
  bindProfile: (payload) => post('/api/members/me/profile', payload),
  updateSelf: (payload) => post('/api/members/me/profile', payload),
  uploadAvatar: (filePath) =>
    new Promise((resolve, reject) => {
      wx.uploadFile({
        url: `${getBaseUrl()}/api/members/me/avatar`,
        filePath,
        name: 'file',
        header: { Authorization: `Bearer ${getToken()}` },
        success(res) {
          try {
            const body = JSON.parse(res.data);
            if (body.code === 0) resolve(body.data);
            else reject(new Error(body.message || '上传失败'));
          } catch (e) {
            reject(new Error('上传失败'));
          }
        },
        fail: () => reject(new Error('网络异常'))
      });
    }),
  confirmSafety: () => post('/api/members/me/safety-confirm'),
  logout: () => post('/api/auth/logout'),

  // 公告板
  announcements: (params) => get('/api/announcements', params),
  readAnnouncement: (id) => post(`/api/announcements/${id}/read`),

  // 消息中心
  messages: (params) => get('/api/messages', params),
  announcementsUnread: () => get('/api/announcements/unread-count'),
  unreadCount: () => get('/api/messages/unread-count'),
  readMessage: (id) => post(`/api/messages/${id}/read`),
  readAllMessages: () => post('/api/messages/read-all'),

  // 约课
  slots: (date, memberBookingIds) =>
    get(
      '/api/booking/slots',
      memberBookingIds && memberBookingIds.length
        ? { date, member_booking_ids: memberBookingIds.join(',') }
        : { date }
    ),
  slotDates: (params) => get('/api/booking/slots/dates', params),
  slotMates: (slotId) => get('/api/booking/slot-mates', { time_slot_id: slotId }),
  boatTypes: (slotId) => get('/api/booking/boat-types', { slot_id: slotId }),
  coaches: (slotId, boatId) =>
    get('/api/booking/coaches', { slot_id: slotId, boat_id: boatId }),
  // 静默模式：错误由预约页用自定义弹窗展示
  submitBooking: (payload) => post('/api/booking', payload, { silent: true }),

  // 座位级预约：艇号列表 / 座位图 / 船员名单
  boats: (slotId, boatTypeId) => get('/api/booking/boats', { slot_id: slotId, boat_type_id: boatTypeId }),
  boatSeats: (slotId, boatId) => get('/api/booking/boat-seats', { slot_id: slotId, boat_id: boatId }),
  crew: (bookingId) => get(`/api/booking/${bookingId}/crew`),
  modifyBooking: (id, data) =>
    post(`/api/booking/${id}/modify`, data, { silent: true }),
  myBookings: (params) => get('/api/booking/mine', params),
  deleteMessage: (id) => del(`/api/messages/${id}`),
  cancelBooking: (id, reason, memberBookingIds) =>
    post(
      `/api/booking/${id}/cancel`,
      {
        reason,
        member_booking_ids: memberBookingIds || null
      },
      { silent: true }
    ),

  // 教练端
  scheduleDaily: (params) => get('/api/schedule/daily', params),
  dailySummary: (params) => get('/api/schedule/daily/summary', params),
  coachFreeBoats: (slotId) => get(`/api/coach/slots/${slotId}/free-boats`),
    // 静默模式：错误由教练端页面用弹窗展示
  coachMark: (bookingId, status) =>
    post(`/api/coach/bookings/${bookingId}/checkin`, { status }, { silent: true }),
    coachAdjust: (bookingId, payload) =>
    post(`/api/coach/bookings/${bookingId}/adjust`, payload, { silent: true }),
  coachCancel: (payload) => post('/api/coach/bookings/cancel', payload),
  coachMine: () => get('/api/coach/mine'),
  coachAvailability: (params) => get('/api/coach/availability', params),
  coachSetAvailability: (payload) => post('/api/coach/availability', payload)
};

module.exports = api;
