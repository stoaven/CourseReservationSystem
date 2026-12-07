/**
 * 统一请求封装。
 *
 * - 自动带上登录令牌
 * - 解包后端统一响应体 {code, message, data}
 * - code != 0 时抛出并提示
 * - 401 时清除本地令牌并跳转登录
 */
const config = require('../config.js');

const TOKEN_KEY = 'rowing_token';

function getBaseUrl() {
  // 优先读取构建时注入的环境变量；缺省用开发地址
  const injected = typeof __wxConfig !== 'undefined' && __wxConfig.envVersion;
  if (injected === 'release') {
    return config.prodBaseUrl;
  }
  return config.devBaseUrl;
}

function getToken() {
  try {
    return wx.getStorageSync(TOKEN_KEY) || '';
  } catch (e) {
    return '';
  }
}

function setToken(token) {
  try {
    wx.setStorageSync(TOKEN_KEY, token);
  } catch (e) {
    // ignore
  }
}

function clearToken() {
  try {
    wx.removeStorageSync(TOKEN_KEY);
  } catch (e) {
    // ignore
  }
}

/**
 * @param {object} options
 * @param {string} options.url      以 / 开头的接口路径
 * @param {string} [options.method]  默认 GET
 * @param {object} [options.data]
 * @param {boolean} [options.silent] 出错时不弹 toast（由页面自行展示）
 */
function request(options) {
  const { url, method = 'GET', data = {}, silent = false } = options;
  const header = { 'Content-Type': 'application/json' };
  const token = getToken();
  if (token) {
    header.Authorization = `Bearer ${token}`;
  }

  return new Promise((resolve, reject) => {
    wx.request({
      url: getBaseUrl() + url,
      method,
      data,
      header,
      timeout: 10000,
      success(res) {
        const body = res.data || {};
        if (res.statusCode === 401) {
          clearToken();
          // reLaunch 清空页面栈：登录页成为唯一页面，无返回按钮、无法跳回其他页面
          wx.reLaunch({ url: '/pages/auth/login/index' });
          reject(new Error(body.message || '登录已失效'));
          return;
        }
        if (body.code === 0) {
          resolve(body.data);
          return;
        }
        const err = new Error(body.message || '请求失败');
        err.code = body.code;
        if (!silent) {
          wx.showToast({ title: err.message, icon: 'none', duration: 2500 });
        }
        reject(err);
      },
      fail(err) {
        // 真机最常见的失败原因：devBaseUrl 是 127.0.0.1，手机连不上电脑
        const e = new Error(`无法连接服务器（${getBaseUrl()}），请检查后端是否启动、手机与电脑是否同网络`);
        console.error('[rowing] 请求失败:', getBaseUrl() + url, err && err.errMsg);
        if (!silent) {
          wx.showToast({ title: '无法连接服务器', icon: 'none' });
        }
        reject(e);
      }
    });
  });
}

module.exports = {
  request,
  getBaseUrl,
  get: (url, data, opts) => request({ url, method: 'GET', data, ...(opts || {}) }),
  post: (url, data, opts) => request({ url, method: 'POST', data, ...(opts || {}) }),
  del: (url, opts) => request({ url, method: 'DELETE', ...(opts || {}) }),
  getToken,
  setToken,
  clearToken
};
