const api = require('../../../utils/api.js');
const { loadMedia, absMediaUrl } = require('../../../utils/media.js');

const GENDER_OPTIONS = ['未填', '男', '女', '其他'];
const GENDER_VALUES = ['', 'male', 'female', 'other'];
const ID_TYPE_OPTIONS = ['身份证', '护照'];
const ID_TYPE_VALUES = ['id_card', 'passport'];

Page({
  data: {
    loaded: false,
    avatarUrl: '',
    avatarBroken: false,
    form: {
      name: '',
      nickname: '',
      gender: '',
      phone: '',
      id_number: '',
      id_type: 'id_card',
      ec_name: '',
      ec_relation: '',
      ec_phone: ''
    },
    genderOptions: GENDER_OPTIONS,
    genderIndex: 0,
    idTypeOptions: ID_TYPE_OPTIONS,
    idTypeIndex: 0,
    saving: false
  },

  onLoad() {
    this.fetchProfile();
  },

  fetchProfile() {
    api
      .me({ silent: true })
      .then((data) => {
        const m = data.member;
        this.setData({
          loaded: true,
          avatarBroken: false,
          avatarUrl: absMediaUrl(m.avatar_url) || '',   // 占位；http 地址随后由 loadMedia 换成本地临时文件
          form: {
            name: m.name || '',
            nickname: m.nickname || m.name || '',
            gender: m.gender || '',
            phone: m.phone || '',
            id_number: m.id_number || '',
            id_type: m.id_type || 'id_card',
            ec_name: m.ec_name || '',
            ec_relation: m.ec_relation || '',
            ec_phone: m.ec_phone || ''
          },
          genderIndex: { '': 0, male: 1, female: 2, other: 3 }[m.gender || ''] || 0,
          idTypeIndex: m.id_type === 'passport' ? 1 : 0
        });
        // 真机上 <image> 直连 http 局域网图片可能不显示，下载完成后替换为本地临时文件
        if (m.avatar_url && absMediaUrl(m.avatar_url).indexOf('http://') === 0) {
          loadMedia(m.avatar_url, (local) => this.setData({ avatarUrl: local }));
        }
      })
      .catch(() => {
        wx.showToast({ title: '加载失败', icon: 'none' });
      });
  },

  onNameInput(e) {
    this.setData({ 'form.name': e.detail.value });
  },

  onNicknameInput(e) {
    this.setData({ 'form.nickname': e.detail.value });
  },

  onPhoneInput(e) {
    this.setData({ 'form.phone': e.detail.value });
  },

  onIdNumberInput(e) {
    this.setData({ 'form.id_number': e.detail.value });
  },

  onEcNameInput(e) {
    this.setData({ 'form.ec_name': e.detail.value });
  },

  onEcRelationInput(e) {
    this.setData({ 'form.ec_relation': e.detail.value });
  },

  onEcPhoneInput(e) {
    this.setData({ 'form.ec_phone': e.detail.value });
  },

  onGenderChange(e) {
    const idx = Number(e.detail.value);
    this.setData({ genderIndex: idx, 'form.gender': GENDER_VALUES[idx] });
  },

  onIdTypeChange(e) {
    const idx = Number(e.detail.value);
    this.setData({ idTypeIndex: idx, 'form.id_type': ID_TYPE_VALUES[idx] });
  },

  /** 编辑页内也可直接换头像 */
  /** 头像文件丢失：回退默认头像并允许直接点击重传 */
  onAvatarError() {
    this.setData({ avatarUrl: '', avatarBroken: false });
  },

    chooseAvatar() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sizeType: ['compressed'],
      success: (res) => {
        wx.showLoading({ title: '上传中' });
        api
          .uploadAvatar(res.tempFiles[0].tempFilePath)
          .then((d) => {
            wx.hideLoading();
            wx.showToast({ title: '头像已更新', icon: 'success' });
            // 先占位再换本地临时文件（真机 http 图片兼容）
            this.setData({ avatarUrl: absMediaUrl(d.avatar_url) });
            loadMedia(d.avatar_url, (local) => this.setData({ avatarUrl: local }));
          })
          .catch((e) => {
            wx.hideLoading();
            wx.showToast({ title: e.message || '上传失败', icon: 'none' });
          });
      }
    });
  },

  save() {
    const f = this.data.form;
    if (!f.name || !f.name.trim()) {
      wx.showToast({ title: '姓名不能为空', icon: 'none' });
      return;
    }
    if (!f.nickname || !f.nickname.trim()) {
      wx.showToast({ title: '昵称不能为空', icon: 'none' });
      return;
    }
    if (!f.phone || !f.phone.trim()) {
      wx.showToast({ title: '手机号不能为空', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    api
      .updateSelf({
        name: f.name.trim(),
        nickname: f.nickname.trim(),
        gender: f.gender || null,
        phone: f.phone.trim(),
        id_number: f.id_number ? f.id_number.trim() : null,
        id_type: f.id_type || null,
        ec_name: f.ec_name ? f.ec_name.trim() : null,
        ec_relation: f.ec_relation ? f.ec_relation.trim() : null,
        ec_phone: f.ec_phone ? f.ec_phone.trim() : null
      })
      .then(() => {
        wx.showToast({ title: '已保存', icon: 'success' });
        setTimeout(() => wx.navigateBack(), 700);
      })
      .catch(() => {})
      .finally(() => this.setData({ saving: false }));
  }
});
