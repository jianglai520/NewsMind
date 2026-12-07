/** 纯内存接口回归：不访问网络、不修改真实账号与数据库。 */
import { beforeEach, test } from 'node:test'
import assert from 'node:assert/strict'
import { createApp, nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { createPersistedState } from 'pinia-plugin-persistedstate'

const memory = new Map()
globalThis.localStorage = { getItem: (key) => memory.get(key) ?? null, setItem: (key, value) => memory.set(key, value), removeItem: (key) => memory.delete(key) }
const { http, readPage } = await import('../src/services/api.js')
const { useUserStore } = await import('../src/store/user.js')
const { useFavoriteStore } = await import('../src/store/modules/favorite.js')
const { useHistoryStore } = await import('../src/store/modules/history.js')
const { useNewsStore } = await import('../src/store/modules/news.js')
const { safeRedirect } = await import('../src/utils/navigation.js')
const { formatDate } = await import('../src/utils/date.js')
const ok = (data, config) => ({ status: 200, statusText: 'OK', headers: {}, config, data: { code: 200, message: '成功', data } })
const failure = (status) => Object.assign(new Error('不应泄露的内部内容'), { isAxiosError: true, response: { status, data: { message: status === 400 ? '原密码不正确' : '内部内容' } } })
const page = (ids, hasMore = false) => ({ list: ids.map((id) => ({ id, title: `新闻${id}`, lastViewedAt: '2026-12-07T00:00:00Z' })), total: ids.length, hasMore })
function activate() { const pinia = createPinia(); pinia.use(createPersistedState()); createApp({}).use(pinia); setActivePinia(pinia); return pinia }
function login(token = '测试令牌', id = 1) { const user = useUserStore(); user.$patch({ token, userInfo: { id, username: `user${id}` }, isLogin: true }); return user }
function deferred() { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b }); return { promise, resolve, reject } }
async function flush() { await new Promise((resolve) => setImmediate(resolve)) }
beforeEach(() => { memory.clear(); activate(); http.defaults.adapter = async (config) => ok(null, config) })

test('受保护接口使用原始令牌组成 Bearer 请求头', async () => {
  const user = login(); let config
  http.defaults.adapter = async (c) => { config = c; return ok({ id: 1 }, c) }
  assert.equal((await user.getUserInfoDetail()).success, true)
  assert.equal(config.headers.Authorization, 'Bearer 测试令牌')
})
test('公开列表不携带身份请求头', async () => {
  login(); const news = useNewsStore(); news.selectCategory(1)
  http.defaults.adapter = async (c) => { assert.equal(c.headers.Authorization, undefined); return ok(page([1]), c) }
  assert.equal((await news.getNewsList()).success, true)
})
test('401 注销身份，清除收藏、历史与旧版共享缓存', async () => {
  const user = login(); useFavoriteStore().favorites = [{ id: 5 }]; useHistoryStore().history = [{ id: 6 }]
  localStorage.setItem('news_favorites', '旧缓存'); localStorage.setItem('news_history', '旧缓存')
  http.defaults.adapter = async () => { throw failure(401) }
  assert.equal((await user.getUserInfoDetail()).needReLogin, true)
  assert.equal(user.token, ''); assert.deepEqual(useFavoriteStore().favorites, []); assert.deepEqual(useHistoryStore().history, [])
  assert.equal(localStorage.getItem('news_favorites'), null); assert.equal(localStorage.getItem('news_history'), null)
})
for (const status of [400, 422, 500, 503]) test(`${status} 不注销身份、不伪装成功`, async () => {
  const user = login(); http.defaults.adapter = async () => { throw failure(status) }
  const result = await user.updatePassword('旧密码', '新密码')
  assert.equal(result.success, false); assert.equal(user.getLoginStatus, true)
  if (status >= 500) assert.ok(!result.message.includes('内部内容'))
})
test('断网保留身份并提示手动重试', async () => {
  const user = login(); http.defaults.adapter = async () => { throw Object.assign(new Error(), { isAxiosError: true }) }
  const result = await user.getUserInfoDetail()
  assert.equal(result.success, false); assert.equal(user.getLoginStatus, true); assert.match(result.message, /后端/)
})
test('改密 code200 data:null 成功后退出，发送正确驼峰字段', async () => {
  const user = login(); http.defaults.adapter = async (c) => { assert.equal(c.url, '/api/user/password'); assert.equal(c.method, 'put'); assert.deepEqual(JSON.parse(c.data), { oldPassword: '旧密码', newPassword: '新密码' }); return ok(null, c) }
  const result = await user.updatePassword('旧密码', '新密码')
  assert.equal(result.success, true); assert.equal(result.needReLogin, true); assert.equal(user.token, '')
})
test('旧账号成功响应不能覆盖新账号', async () => {
  const user = login('A'); const pending = deferred()
  http.defaults.adapter = () => pending.promise
  const task = user.getUserInfoDetail(); await flush(); user.logout(); login('B', 2)
  pending.resolve(ok({ id: 1, username: 'A' })); assert.equal((await task).stale, true); assert.equal(user.userInfo.id, 2)
})
test('旧账号迟到 401 不能注销新账号', async () => {
  const user = login('A'); const pending = deferred(); http.defaults.adapter = () => pending.promise
  const task = user.getUserInfoDetail(); await flush(); user.logout(); login('B', 2)
  pending.reject(failure(401)); assert.equal((await task).stale, true); assert.equal(user.token, 'B')
})
test('退出再以相同令牌登录，旧响应仍被会话代次阻挡', async () => {
  const user = login('A'); const pending = deferred(); http.defaults.adapter = () => pending.promise
  const task = user.getUserInfoDetail(); await flush(); user.logout(); login('A', 2)
  pending.resolve(ok({ id: 1 })); assert.equal((await task).stale, true); assert.equal(user.userInfo.id, 2)
})
test('晚到的登录响应不能撤销用户退出', async () => {
  const user = useUserStore(), pending = deferred(); http.defaults.adapter = () => pending.promise
  const task = user.login({ username: 'test', password: 'password' }); await flush(); user.logout()
  pending.resolve(ok({ token: 'A', userInfo: { id: 1 } })); assert.equal((await task).stale, true); assert.equal(user.token, '')
})
test('持久化只保存身份，刷新可恢复，退出后刷新不恢复', async () => {
  const user = login(); user.sessionVersion = 9; await nextTick()
  const saved = JSON.parse(localStorage.getItem('newsmind-user-v1'))
  assert.deepEqual(Object.keys(saved).sort(), ['isLogin', 'token', 'userInfo'])
  activate(); assert.equal(useUserStore().token, '测试令牌'); useUserStore().logout(); await nextTick()
  activate(); assert.equal(useUserStore().getLoginStatus, false)
})
test('收藏状态查询与 PUT/DELETE 路径正确，false 是成功取消', async () => {
  login(); const store = useFavoriteStore(), calls = []
  http.defaults.adapter = async (c) => { calls.push([c.method, c.url, c.data]); return ok({ newsId: 3, isFavorite: c.method !== 'delete' }, c) }
  assert.equal((await store.checkFavoriteStatusApi(3)).isFavorite, true)
  assert.equal((await store.addFavoriteApi(3)).success, true)
  assert.equal((await store.removeFavoriteApi(3)).success, true); assert.equal(store.isFavorite(3), false)
  assert.deepEqual(calls, [['get', '/api/news/favorites/3', undefined], ['put', '/api/news/favorites/3', undefined], ['delete', '/api/news/favorites/3', undefined]])
})
test('重复收藏请求被阻止，失败不修改已知收藏状态', async () => {
  login(); const store = useFavoriteStore(), pending = deferred(); store.states[3] = true
  http.defaults.adapter = () => pending.promise
  const task = store.removeFavoriteApi(3); await flush()
  assert.equal((await store.removeFavoriteApi(3)).success, false)
  pending.reject(failure(500)); assert.equal((await task).success, false); assert.equal(store.isFavorite(3), true); assert.equal(store.pending[3], undefined)
})
test('收藏分页使用后端 hasMore，不从当前分页猜测未加载新闻的收藏状态', async () => {
  login(); const store = useFavoriteStore()
  http.defaults.adapter = async (c) => { assert.equal(c.url, '/api/news/favorites/list'); assert.deepEqual(c.params, { page: 1, pageSize: 10 }); return ok(page([3]), c) }
  await store.getFavoriteListApi(); assert.equal(store.states[3], true); assert.equal(store.states[4], undefined); assert.equal(store.hasMore, false)
})
test('取消收藏使更早的列表响应失效', async () => {
  login(); const store = useFavoriteStore(), pending = deferred()
  http.defaults.adapter = (c) => c.method === 'get' ? pending.promise : Promise.resolve(ok({ newsId: 3, isFavorite: false }, c))
  const task = store.getFavoriteListApi(); await flush(); await store.removeFavoriteApi(3)
  pending.resolve(ok(page([3]))); assert.equal((await task).stale, true); assert.deepEqual(store.favorites, []); assert.equal(store.states[3], false)
})
test('收藏列表失败无本地 fallback，页码不前进', async () => {
  login(); const store = useFavoriteStore(); localStorage.setItem('news_favorites', '[{"id":123}]')
  http.defaults.adapter = async () => { throw failure(500) }
  assert.equal((await store.getFavoriteListApi()).success, false); assert.equal(store.page, 0); assert.deepEqual(store.favorites, []); assert.ok(store.error)
})
test('历史 GET 列表只读；POST 空 body 显式记录且不伪造时间', async () => {
  login(); const store = useHistoryStore(), calls = []
  http.defaults.adapter = async (c) => { calls.push(c); return ok(c.method === 'get' ? page([3]) : null, c) }
  await store.getHistoryListApi(); assert.equal(store.history[0].lastViewedAt, '2026-12-07T00:00:00Z')
  await store.addHistoryApi(3); assert.deepEqual(calls.map((c) => [c.method, c.url]), [['get', '/api/news/history/list'], ['post', '/api/news/history/3']]); assert.equal(calls[1].data, undefined); assert.deepEqual(store.history, [])
})
for (const kind of ['favorite', 'history']) test(`${kind} 旧列表不能回写新账号`, async () => {
  const user = login('A'), store = kind === 'favorite' ? useFavoriteStore() : useHistoryStore(), pending = deferred()
  http.defaults.adapter = () => pending.promise
  const task = kind === 'favorite' ? store.getFavoriteListApi() : store.getHistoryListApi(); await flush(); user.logout(); login('B', 2)
  pending.resolve(ok(page([3]))); assert.equal((await task).stale, true); assert.deepEqual(kind === 'favorite' ? store.favorites : store.history, [])
})
test('分类 A 慢 B 快：只显示 B，参数正确', async () => {
  const store = useNewsStore(), pending = deferred()
  http.defaults.adapter = (c) => c.params.categoryId === 1 ? pending.promise : Promise.resolve(ok(page([2]), c))
  const task = store.changeCategory(1); await flush(); await store.changeCategory(2); pending.resolve(ok(page([1])))
  await task; assert.equal(store.currentCategory, 2); assert.deepEqual(store.newsList.map((x) => x.id), [2]); assert.equal(store.loading, false)
})
test('满页但 hasMore=false 时不额外请求下一页', async () => {
  const store = useNewsStore(); store.selectCategory(1); let count = 0
  http.defaults.adapter = async (c) => { count++; return ok(page(Array.from({ length: 10 }, (_, i) => i + 1)), c) }
  await store.getNewsList(); await store.getNewsList(); assert.equal(count, 1); assert.equal(store.finished, true)
})
test('列表失败不自动循环，不前进页码；显式重试后恢复', async () => {
  const store = useNewsStore(); store.selectCategory(1); let count = 0
  http.defaults.adapter = async () => { count++; throw failure(503) }
  await store.getNewsList(); await flush(); assert.equal(count, 1); assert.equal(store.page, 0); assert.equal(store.loading, false); assert.ok(store.listError)
  http.defaults.adapter = async (c) => ok(page([2]), c)
  assert.equal((await store.getNewsList()).success, true); assert.equal(store.page, 1); assert.equal(store.listError, '')
})
test('下一页失败保留已有列表与页码', async () => {
  const store = useNewsStore(); store.selectCategory(1)
  http.defaults.adapter = async (c) => c.params.page === 1 ? ok(page([1], true), c) : Promise.reject(failure(500))
  await store.getNewsList(); await store.getNewsList(); assert.equal(store.page, 1); assert.deepEqual(store.newsList.map((x) => x.id), [1])
})
test('详情失败清空旧正文，404 不被视作成功', async () => {
  const store = useNewsStore(); store.newsDetail = { id: 1, content: '旧正文' }
  http.defaults.adapter = async () => { throw failure(404) }
  assert.equal((await store.getNewsDetail(2)).success, false); assert.deepEqual(store.newsDetail, {}); assert.equal(store.detailStatus, 404)
})
test('详情 A 迟到不能覆盖 B，也不产生历史写入', async () => {
  const store = useNewsStore(), pending = deferred(), calls = []
  http.defaults.adapter = (c) => { calls.push(c); return c.params.id === 1 ? pending.promise : Promise.resolve(ok({ id: 2, content: 'B' }, c)) }
  const task = store.getNewsDetail(1); await flush(); await store.getNewsDetail(2); pending.resolve(ok({ id: 1, content: 'A' }))
  assert.equal((await task).stale, true); assert.equal(store.newsDetail.id, 2); assert.ok(calls.every((c) => c.method === 'get'))
})
test('非法详情编号不发请求，卸载使迟到详情失效', async () => {
  const store = useNewsStore(); http.defaults.adapter = () => assert.fail('非法编号不应联网')
  for (const id of [0, -1, NaN, 1.2, 2147483648]) assert.equal((await store.getNewsDetail(id)).success, false)
  const pending = deferred(); http.defaults.adapter = () => pending.promise
  const task = store.getNewsDetail(1); await flush(); store.invalidateDetail(); pending.resolve(ok({ id: 1, content: '正文' }))
  assert.equal((await task).stale, true); assert.deepEqual(store.newsDetail, {})
})
test('分类失败不生成假分类，格式错误分页被拒绝', async () => {
  const store = useNewsStore(); http.defaults.adapter = async () => { throw failure(500) }
  assert.equal(await store.getCategories(), false); assert.deepEqual(store.categories, []); assert.equal(store.currentCategory, null)
  assert.throws(() => readPage({ list: [], total: 0, hasMore: 'false' }))
})
test('安全返回地址拒绝外站、编码绕过和登录循环', () => {
  for (const value of ['https://evil.test', '//evil.test', '/\\evil.test', '/login', '/register', '/homeevil', '/%2Fevil', '/home/../login', ['x'], null]) assert.equal(safeRedirect(value), '/home')
  for (const value of ['/favorite', '/news/detail/12', '/home?categoryId=3']) assert.equal(safeRedirect(value), value)
})
test('时间使用服务端 UTC，缺失或非法值显示占位符', () => {
  assert.equal(formatDate(null), '—'); assert.equal(formatDate('错误'), '—'); assert.ok(formatDate('2026-12-07T00:00:00Z').includes('2026'))
})
test('收藏状态的旧查询不能覆盖后完成的取消收藏', async () => {
  login(); const store = useFavoriteStore(), pending = deferred()
  http.defaults.adapter = (c) => c.method === 'get' ? pending.promise : Promise.resolve(ok({ newsId: 3, isFavorite: false }, c))
  const task = store.checkFavoriteStatusApi(3); await flush(); await store.removeFavoriteApi(3)
  pending.resolve(ok({ newsId: 3, isFavorite: true })); assert.equal((await task).stale, true); assert.equal(store.isFavorite(3), false)
})
test('分类请求乱序时只应用最后一次结果', async () => {
  const store = useNewsStore(), pending = deferred(); let count = 0
  http.defaults.adapter = (c) => ++count === 1 ? pending.promise : Promise.resolve(ok([{ id: 2, name: '新分类' }], c))
  const task = store.getCategories(); await flush(); await store.getCategories(); pending.resolve(ok([{ id: 1, name: '旧分类' }]))
  assert.equal(await task, false); assert.equal(store.categories[0].id, 2); assert.equal(store.categoriesLoading, false)
})
test('畸形登录和资料响应不污染身份', async () => {
  const user = useUserStore(); http.defaults.adapter = async (c) => ok({ token: {}, userInfo: { id: 1 } }, c)
  assert.equal((await user.login({ username: 'test', password: 'password' })).success, false); assert.equal(user.token, '')
  login(); http.defaults.adapter = async (c) => ok(null, c)
  assert.equal((await user.getUserInfoDetail()).success, false); assert.equal(user.userInfo.id, 1); assert.equal(user.token, '测试令牌')
})
