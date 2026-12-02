#!/usr/bin/env node
/**
 * 联调检查：验证小程序请求层配置的后端地址可达、响应信封一致。
 * 不依赖微信开发者工具，可在命令行直接运行。
 *
 *   node scripts/check-api.js
 */
const path = require('path');
const config = require(path.join(__dirname, '..', 'config.js'));

const baseUrl =
  process.env.ROWING_API_BASE || config.devBaseUrl;

async function main() {
  const res = await fetch(`${baseUrl}/health`);
  const body = await res.json();

  if (res.status !== 200) {
    throw new Error(`健康检查失败: HTTP ${res.status}`);
  }
  if (!('code' in body) || !('message' in body) || !('data' in body)) {
    throw new Error(`响应信封不符合 {code,message,data}: ${JSON.stringify(body)}`);
  }
  if (body.code !== 0) {
    throw new Error(`健康检查返回非零 code: ${body.code}`);
  }
  console.log(`OK  ${baseUrl}/health -> ${JSON.stringify(body)}`);
}

main().catch((err) => {
  console.error(`FAIL ${err.message}`);
  process.exit(1);
});
