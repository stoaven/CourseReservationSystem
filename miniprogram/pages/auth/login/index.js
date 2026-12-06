const api = require('../../../utils/api.js');
const { setToken } = require('../../../utils/request.js');

Page({
  data: {
    phone: '',
    password: '',
    submitting: false,
    dlgShow: false,
    dlgMsg: '',
    warnShow: false,
    warnMsg: '',
    // 首次绑定后的资料补充表单
    bindShow: false,
    idTypes: ['身份证', '护照'],
    idTypeIndex: 0,
    idNumber: '',
    genders: ['男', '女', '其他'],
    genderIndex: -1,
    ecName: '',
    ecRelations: ['亲属', '朋友', '子女', '父母', '其他', '配偶'],
    ecRelationIndex: -1,
    ecPhone: '',
    saving: false
  },

  onLoad() {
    // 先尝试微信自动登录：已绑定过的微信直接进系统，不再要求绑定表单。
    // 未绑定时后端返回 40102，停留本页由用户手动绑定。
    this.tryAutoLogin();
  },

  async tryAutoLogin() {
    // 用户显式退出后不再自动登录，直到手动登录成功
    try {
      if (wx.getStorageSync('rowing_logged_out')) { return; }
    } catch (e) {
      // ignore
    }
    try {
      const code = await this.getLoginCode();
      const data = await api.login(code);
      setToken(data.token);
      try {
        wx.removeStorageSync('rowing_logged_out');
      } catch (e) {
        // ignore
      }
      const app = getApp();
      app.globalData.member = data.member;
      app.globalData.isCoach = !!data.member.is_coach;
      const name = (data.member && data.member.name) || '';
      this.setData({ dlgShow: true, dlgMsg: `欢迎回来，${name}` });
    } catch (e) {
      // 40102（未绑定）/ 网络失败：停留绑定页，由用户手动操作
    }
  },

  closeDlg() {
    this.setData({ dlgShow: false });
    wx.switchTab({ url: '/pages/board/index' });
  },

  /** 表单校验提示弹窗：确认后留在本页 */
  warnClose() {
    this.setData({ warnShow: false });
  },

  noop() {},

  onIdTypeChange(e) {
    this.setData({ idTypeIndex: Number(e.detail.value) });
  },
  onIdNumberInput(e) {
    this.setData({ idNumber: e.detail.value.trim() });
  },
  onGenderChange(e) {
    this.setData({ genderIndex: Number(e.detail.value) });
  },
  onEcNameInput(e) {
    this.setData({ ecName: e.detail.value.trim() });
  },
  onEcRelationChange(e) {
    this.setData({ ecRelationIndex: Number(e.detail.value) });
  },
  onEcPhoneInput(e) {
    this.setData({ ecPhone: e.detail.value.trim() });
  },

  /** 资料补充表单提交：保存后进入公告板 */
  submitProfile() {
    const { idTypes, idTypeIndex, idNumber, genders, genderIndex, ecName,
            ecRelations, ecRelationIndex, ecPhone } = this.data;
    if (!idNumber || idNumber.length < 4) {
      wx.showToast({ title: '请填写证件号', icon: 'none' });
      return;
    }
    if (genderIndex < 0) {
      wx.showToast({ title: '请选择性别', icon: 'none' });
      return;
    }
    if (!ecName) {
      wx.showToast({ title: '请填写紧急联系人', icon: 'none' });
      return;
    }
    if (ecRelationIndex < 0) {
      wx.showToast({ title: '请选择与紧急联系人的关系', icon: 'none' });
      return;
    }
    if (!ecPhone || !/^1\d{10}$/.test(ecPhone)) {
      wx.showToast({ title: '请填写紧急联系人电话', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    api
      .updateSelf({
        id_type: idTypeIndex === 1 ? 'passport' : 'id_card',
        id_number: idNumber,
        gender: ['male', 'female', 'other'][genderIndex],
        ec_name: ecName,
        ec_relation: ecRelations[ecRelationIndex],
        ec_phone: ecPhone
      })
      .then(() => {
        // 不弹提示，直接进入公告板；若未确认安全须知，公告板会弹出强制确认层
        wx.switchTab({ url: '/pages/board/index' });
      })
      .catch((err) => {
        this.setData({ saving: false });
        wx.showModal({
          title: '保存失败',
          content: (err && err.message) || '请稍后重试',
          showCancel: false,
          confirmText: '知道了'
        });
      });
  },

  onPhoneInput(e) {
    this.setData({ phone: e.detail.value.trim() });
  },

  onPasswordInput(e) {
    this.setData({ password: e.detail.value });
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
    const { phone, password } = this.data;
    if (!phone) {
      this.setData({ warnShow: true, warnMsg: '请填写手机号' });
      return;
    }
    if (!password) {
      this.setData({ warnShow: true, warnMsg: '请填写登录密码' });
      return;
    }
    this.setData({ submitting: true });
    try {
      const code = await this.getLoginCode();
      const data = await api.login(code, phone, password);
      setToken(data.token);
      try {
        wx.removeStorageSync('rowing_logged_out');
      } catch (e) {
        // ignore
      }
      // 更新全局登录态，供公告板的安全须知弹层判断
      const app = getApp();
      app.globalData.member = data.member;
      app.globalData.isCoach = !!data.member.is_coach;
      if (data.auto) {
        // 已绑定过的微信重复提交表单：后端按 openid 直登，走白色确认弹窗
        const nm = (data.member && data.member.name) || '';
        this.setData({ dlgShow: true, dlgMsg: `欢迎回来，${nm}` });
        return;
      }
      // 首次绑定成功：弹出资料补充表单，填写完整后进入系统
      const m = data.member || {};
      const map = ['身份证', '护照'];
      this.setData({
        bindShow: true,
        idTypeIndex: Math.max(0, map.indexOf(m.id_type)),
        idNumber: m.id_number || '',
        genderIndex: m.gender ? Math.max(0, ['male', 'female', 'other'].indexOf(m.gender)) : -1,
        ecName: m.ec_name || '',
        ecRelationIndex: m.ec_relation ? Math.max(0, this.data.ecRelations.indexOf(m.ec_relation)) : -1,
        ecPhone: m.ec_phone || ''
      });
    } catch (e) {
      // 匹配失败由后端返回明确文案
    } finally {
      this.setData({ submitting: false });
    }
  }
});
