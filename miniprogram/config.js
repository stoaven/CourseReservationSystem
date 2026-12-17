/**
 * 环境配置。开发期指向本地后端，上线时切换为生产域名。
 */
// 真机预览/调试时，127.0.0.1 指向手机自身，连不上电脑！
// 需改成电脑的局域网 IP（系统设置查看，如 192.168.x.x），
// 且手机与电脑连同一 WiFi，后端启动改为 --host 0.0.0.0。
module.exports = {
  // 开发环境：微信开发者工具需勾选「不校验合法域名」
  devBaseUrl: 'https://rowing.tcrun.online',
  // devBaseUrl: 'http://127.0.0.1:30881',
  // devBaseUrl: 'http://192.168.31.48:30881',
  // devBaseUrl: 'https://47.117.155.176:30881',
  // devBaseUrl: 'https://www.tcrun.online:30881',
  prodBaseUrl: 'https://rowing.tcrun.online',

  // 订阅消息模板 ID（上线前替换）
  subscribeTemplateIds: {
    booked: 'TEMPLATE_BOOKED',
    reminder: 'TEMPLATE_REMINDER',
    slotFull: 'TEMPLATE_SLOT_FULL'
  }
};
