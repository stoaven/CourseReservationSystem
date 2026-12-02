const api = require('../../../utils/api.js');
const { setToken } = require('../../../utils/request.js');

Page({
  data: {
    phone: '',
    idNumber: '',
    idType: 'id_card',
    idTypes: ['身份证', '护照'],
    idTypeIndex: 0,
    submitting: false
  },

  onLoad() {
    // 不在页面加载时预取 code：code 一次性有效且 5 分钟过期，
    // 停留稍久或第二次提交就会失效。改为每次提交时实时获取（见 submit）。
  },

  onPhoneInput(e) {
    this.setData({ phone: e.detail.value.trim() });
  },

  onIdNumberInput(e) {
    this.setData({ idNumber: e.detail.value.trim() });
  },

  onIdTypeChange(e) {
    const map = ['id_card', 'passport'];
    this.setData({ idTypeIndex: Number(e.detail.value), idType: map[Number(e.detail.value)] });
  },

  /** 实时取微信登录凭证，避免 code 过期或被重复消费 */
  getLoginCode() {
    return new Promise((resolve, reject) => {
      wx.login({
        success: (res) => {
          if (res.code) {
            resolve(res.code);
          } else {
            reject(new Error('微信登录失败'));
          }
        },
        fail: () => reject(new Error('微信登录失败'))
      });
    });
  },

  async submit() {
    const { phone, idNumber } = this.data;
    if (!phone) {
      wx.showToast({ title: '请填写手机号', icon: 'none' });
      return;
    }
    if (!idNumber) {
      wx.showToast({ title: '请填写完整证件号', icon: 'none' });
      return;
    }
    this.setData({ submitting: true });
    try {
      const code = await this.getLoginCode();
      const data = await api.login(code, phone, idNumber, this.data.idType);
      setToken(data.token);
      // 更新全局登录态，供公告板的安全须知弹层判断
      const app = getApp();
      app.globalData.member = data.member;
      app.globalData.isCoach = !!data.member.is_coach;
      wx.showToast({ title: '绑定成功', icon: 'success' });
      // 跳公告板首屏；若未确认安全须知，公告板会弹出强制确认层
      setTimeout(() => wx.switchTab({ url: '/pages/board/index' }), 800);
    } catch (e) {
      // 匹配失败由后端返回明确文案
    } finally {
      this.setData({ submitting: false });
    }
  }
});
