/** 登录后只返回站内已知页面，不接受外部地址或登录循环。 */
export function safeRedirect(value) {
  if (typeof value !== 'string' || /[\\\s\u0000-\u001f%]/.test(value)) return '/home'
  return /^\/(?:home|category|my|profile|favorite|history|settings|aichat|news\/detail\/[1-9]\d*)(?:[?#]|$)/.test(value) ? value : '/home'
}
