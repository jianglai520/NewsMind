// 本地浏览器验收，拦截全部业务接口，不访问真实数据库。
const { chromium } = require(process.env.PLAYWRIGHT_CORE_PATH || 'playwright-core')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const cwd = path.resolve(__dirname, '..')
const artifacts = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'newsmind-browser-'))
const server = spawn(process.execPath, [path.join(cwd, 'node_modules/vite/bin/vite.js'), 'preview', '--host', '127.0.0.1', '--port', '4198', '--strictPort'], { cwd, windowsHide: true, stdio: 'pipe' })
let browser
const results = []
async function check(name, fn) { await fn(); results.push(name); console.log('通过：' + name) }
;(async () => {
  await Promise.race([once(server.stdout, 'data'), new Promise((_, reject) => setTimeout(() => reject(new Error('预览服务启动超时')), 10000))])
  browser = await chromium.launch({ channel: 'msedge', headless: true })
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const page = await context.newPage(), errors = [], warnings = [], calls = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'warning' || message.type() === 'warn') warnings.push(message.text()) })
  await context.route('https://**', (route) => route.abort())
  const user = { id: 1, username: 'browser_test', nickname: '浏览器测试', bio: '个人简介' }
  const item = (id) => ({ id, title: `验收新闻${id}`, description: '接口拦截测试数据', author: '测试来源', views: 0, publishTime: '2026-12-07T00:00:00Z', categoryId: 1, content: '正文第一段\n正文第二段', lastViewedAt: '2026-12-07T00:00:00Z' })
  let favorite = false, expired = false, listsFailed = false
  await context.route('**/api/**', async (route) => {
    const request = route.request(), url = new URL(request.url()), method = request.method(), pathname = url.pathname
    calls.push({ pathname, method, headers: request.headers() })
    const reply = (data, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message: status === 200 ? '成功' : '请登录或重新登录', data }) })
    if (pathname === '/api/user/login' || pathname === '/api/user/register') return reply({ token: 'browser-test-token', userInfo: user })
    if (pathname === '/api/user/info') return reply(expired ? null : user, expired ? 401 : 200)
    if (pathname === '/api/user/update') { user.bio = request.postDataJSON().bio; return reply(user) }
    if (pathname === '/api/user/password') return reply(null)
    if (pathname === '/api/news/categories') return reply([{ id: 1, name: '科技', slug: 'tech' }, { id: 2, name: '财经', slug: 'finance' }])
    if (pathname === '/api/news/list') return reply(listsFailed ? null : { list: [item(Number(url.searchParams.get('categoryId')))], total: 1, hasMore: false }, listsFailed ? 503 : 200)
    if (pathname === '/api/news/detail') return reply(item(Number(url.searchParams.get('id'))))
    if (pathname === '/api/news/favorites/list') return reply({ list: favorite ? [item(1)] : [], total: favorite ? 1 : 0, hasMore: false })
    if (/\/api\/news\/favorites\/\d+$/.test(pathname)) { if (method === 'PUT') favorite = true; if (method === 'DELETE') favorite = false; return reply({ newsId: 1, isFavorite: favorite }) }
    if (pathname === '/api/news/history/list') return reply({ list: [item(1)], total: 1, hasMore: false })
    if (/\/api\/news\/history\/\d+$/.test(pathname) && method === 'POST') return reply(null)
    throw new Error('未定义接口：' + pathname)
  })
  async function go(url) { await page.goto('http://127.0.0.1:4198' + url); await page.waitForTimeout(200) }
  async function text(value) { await page.getByText(value, { exact: true }).first().waitFor() }
  async function signIn() { await page.getByPlaceholder('请输入用户名').fill('browser_test'); await page.getByPlaceholder('请输入密码', { exact: true }).fill('Browser_test_123'); await page.getByRole('button', { name: '登录', exact: true }).click() }
  await check('匿名访问收藏跳登录，登录返回收藏页', async () => {
    await go('/favorite'); assert.match(page.url(), /login/); await signIn(); await page.waitForURL('**/favorite'); await text('暂无收藏')
  })
  await check('首页分类切换与详情，显式记录历史', async () => {
    await go('/home'); await text('验收新闻1'); await page.getByRole('tab', { name: '财经' }).click(); await text('验收新闻2')
    await go('/news/detail/1'); await text('正文第一段'); await page.waitForTimeout(150)
    assert.equal(calls.filter((c) => c.pathname === '/api/news/history/1' && c.method === 'POST').length, 1)
    assert.ok(calls.filter((c) => c.pathname.startsWith('/api/news/history/')).every((c) => c.headers.authorization === 'Bearer browser-test-token'))
  })
  await check('详情收藏、收藏页取消及确认弹窗', async () => {
    await page.getByRole('button', { name: '切换收藏' }).click(); await page.waitForTimeout(200); assert.equal(favorite, true)
    await go('/favorite'); await text('验收新闻1'); await page.getByRole('button', { name: '取消收藏', exact: true }).click()
    await page.getByRole('button', { name: '确认', exact: true }).click(); await text('暂无收藏'); assert.equal(favorite, false)
  })
  await check('历史显示服务端最近浏览时间，无不支持的清空按钮', async () => {
    await go('/history'); await text('验收新闻1'); assert.match(await page.locator('.record-footer').innerText(), /2026/); assert.equal(await page.getByRole('button', { name: /清空/ }).count(), 0)
  })
  await check('资料简介保存，密码表单成功后强制重新登录', async () => {
    await go('/profile'); await page.getByText('个人简介', { exact: true }).first().click()
    await page.locator('textarea').fill('浏览器修改后的简介'); await page.getByRole('button', { name: '保存', exact: true }).click(); await text('浏览器修改后的简介')
    await page.getByText('修改密码', { exact: true }).click()
    await page.locator('input[type=password]').nth(0).fill('Browser_test_123'); await page.locator('input[type=password]').nth(1).fill('New_browser_123'); await page.locator('input[type=password]').nth(2).fill('New_browser_123')
    await page.getByRole('button', { name: '确认修改' }).click(); await page.waitForURL('**/login*')
    const persisted = await page.evaluate(() => JSON.parse(localStorage.getItem('newsmind-user-v1'))); assert.equal(persisted.token, '')
  })
  await check('恢复身份遇 401 时离开私人页面并清身份', async () => {
    await signIn(); await page.waitForURL('**/home'); expired = true
    await go('/profile')
    await page.waitForURL((url) => url.pathname === '/login'); expired = false
    const persisted = await page.evaluate(() => JSON.parse(localStorage.getItem('newsmind-user-v1'))); assert.equal(persisted.token, '')
  })
  await check('503 列表失败不自动循环，手动重试恢复', async () => {
    listsFailed = true; const before = calls.filter((c) => c.pathname === '/api/news/list').length
    await go('/home'); await page.getByRole('button', { name: '重试', exact: true }).waitFor(); await page.waitForTimeout(700)
    assert.equal(calls.filter((c) => c.pathname === '/api/news/list').length - before, 1)
    listsFailed = false; await page.getByRole('button', { name: '重试', exact: true }).click(); await text('验收新闻1')
  })
  await check('设置语言控件已注册，Agent 保持未接入状态', async () => {
    await go('/settings'); await page.getByText('语言设置', { exact: true }).click(); await page.getByRole('radio').first().waitFor()
    await go('/aichat'); assert.match(await page.locator('body').innerText(), /尚未接入|尚未开放|建设中|未接入/)
  })
  assert.deepEqual(errors, [], '浏览器运行时错误')
  assert.equal(warnings.filter((x) => /Failed to resolve component|not defined on instance|Unhandled error/.test(x)).length, 0, warnings.join('\n'))
  // 无业务接口的 Agent 页面用于展示真实未接入状态，不把模拟新闻当成真实成果截图。
  await context.unroute('**/api/**')
  await page.screenshot({ path: path.join(artifacts, 'agent-placeholder.png'), fullPage: true })
  fs.writeFileSync(path.join(artifacts, 'results.json'), JSON.stringify({ interfaceMode: '全部业务接口拦截，不访问真实后端', passed: results, pageErrors: errors, warnings }, null, 2))
  console.log(`浏览器交互验收通过 ${results.length} 项；真实后端未参与。报告：${artifacts}`)
})().catch((error) => { console.error(error); process.exitCode = 1 }).finally(async () => { if (browser) await browser.close(); server.kill() })
