/** 收藏只信任服务端；不持久化或回退到跨用户本地列表。 */
import { defineStore } from 'pinia'
import { useUserStore } from '../user.js'
import { readPage } from '../../services/api.js'
export const useFavoriteStore = defineStore('favorite', {
  state: () => ({ favorites: [], states: {}, statusRequest: {}, total: 0, page: 0, hasMore: false, loading: false, listRequest: 0, error: '', pending: {} }),
  getters: { getFavorites: (s) => s.favorites, isFavorite: (s) => (id) => s.states[id] === true },
  actions: {
    async checkFavoriteStatusApi(id) {
      if (this.pending[id]) return { success: false, busy: true, message: '操作进行中，请稍候' }
      const user = useUserStore(), session = user.captureSession()
      const version = (this.statusRequest[id] || 0) + 1
      this.statusRequest[id] = version
      const result = await user.authenticatedRequest({ method: 'get', url: `/api/news/favorites/${id}` })
      if (!user.isCurrentSession(session) || version !== this.statusRequest[id]) return { success: false, stale: true }
      if (result.success && typeof result.data?.isFavorite === 'boolean') { this.states[id] = result.data.isFavorite; return { ...result, isFavorite: result.data.isFavorite } }
      delete this.states[id]
      return { ...result, success: false, message: result.message || '收藏状态查询失败' }
    },
    async setFavorite(id, favorite) {
      if (this.pending[id]) return { success: false, message: '操作进行中，请稍候' }
      const user = useUserStore(), session = user.captureSession()
      this.statusRequest[id] = (this.statusRequest[id] || 0) + 1
      this.pending[id] = true
      try {
        const result = await user.authenticatedRequest({ method: favorite ? 'put' : 'delete', url: `/api/news/favorites/${id}` })
        if (!user.isCurrentSession(session)) return { success: false, stale: true }
        if (!result.success) return result
        if (result.data?.isFavorite !== favorite) return { success: false, message: '收藏响应格式不正确，请刷新确认' }
        this.states[id] = result.data.isFavorite
        this.listRequest++; this.loading = false; this.favorites = []; this.page = 0; this.total = 0; this.hasMore = false
        return result
      } finally { if (user.isCurrentSession(session)) delete this.pending[id] }
    },
    addFavoriteApi(id) { return this.setFavorite(id, true) },
    removeFavoriteApi(id) { return this.setFavorite(id, false) },
    async getFavoriteListApi(page = 1, pageSize = 10) {
      if (this.loading) return { success: false, busy: true }
      const user = useUserStore(), session = user.captureSession()
      const version = ++this.listRequest
      this.loading = true; this.error = ''
      if (page === 1) { this.favorites = []; this.page = 0; this.total = 0; this.hasMore = false }
      try {
        const result = await user.authenticatedRequest({ method: 'get', url: '/api/news/favorites/list', params: { page, pageSize } })
        if (!user.isCurrentSession(session) || version !== this.listRequest) return { success: false, stale: true }
        if (!result.success) { this.error = result.message; return result }
        const data = readPage(result.data)
        this.favorites = page === 1 ? data.list : [...this.favorites, ...data.list.filter((item) => !this.favorites.some((old) => old.id === item.id))]
        for (const item of data.list) this.states[item.id] = true
        this.total = data.total; this.hasMore = data.hasMore; this.page = page
        return result
      } catch {
        if (user.isCurrentSession(session) && version === this.listRequest) this.error = '收藏列表格式不正确，请重试'
        return { success: false, message: '收藏列表加载失败' }
      } finally { if (user.isCurrentSession(session) && version === this.listRequest) this.loading = false }
    }
  }
})
