/**
 * 后端媒体文件（头像等 /media/...）加载工具。
 *
 * 背景：后端存的媒体路径是相对路径，<image> 直接绑定会在小程序包内解析
 * 而裂图；拼上服务器地址后，开发期 http:// 局域网图片在真机上仍可能不被
 * <image> 组件加载（接口 wx.request 正常）。wx.downloadFile 的域名校验
 * 豁免在真机上最可靠，因此 http 资源先下载成临时文件再展示。
 */
const { getBaseUrl } = require('./request.js');

const _cache = {};

/** 相对路径转绝对地址；外部完整 URL 原样返回 */
function absMediaUrl(u) {
  if (!u || /^https?:\/\//.test(u)) { return u; }
  return getBaseUrl() + u;
}

/**
 * 加载媒体：<image> 的 src 用回调结果。
 * - https/外部 URL：直接返回原地址（正式环境走合法 https 域名）
 * - http 地址（开发期局域网）：downloadFile 成临时文件，带内存缓存；
 *   下载失败回退为直接绑定原地址（模拟器直连本来就可用）
 */
function loadMedia(u, cb) {
  const url = absMediaUrl(u);
  if (!url) { cb(''); return; }
  if (url.indexOf('http://') !== 0) { cb(url); return; }
  if (_cache[url]) { cb(_cache[url]); return; }
  wx.downloadFile({
    url,
    success: (r) => {
      if (r.statusCode === 200) {
        _cache[url] = r.tempFilePath;
        cb(r.tempFilePath);
      } else {
        cb(url);
      }
    },
    fail: () => cb(url)
  });
}

module.exports = { absMediaUrl, loadMedia };
