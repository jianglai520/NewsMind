/** 历史来自后端，使用 lastViewedAt；不保存匿名共享缓存。 */
import { defineStore } from 'pinia'
import { useUserStore } from '../user.js'
import { readPage } from '../../services/api.js'
export const useHistoryStore = defineStore('history', {
  state: () => ({ history: [], total: 0, page: 0, hasMore: false, loading: false, listRequest: 0, error: '' }),
  getters: { getHistory: (s) => s.history },
  actions: {
    async addHistoryApi(id) {
      const user = useUserStore(), session = user.captureSession()
      const result = await user.authenticatedRequest({ method: 'post', url: `/api/news/history/${id}` })
      if (result.success && user.isCurrentSession(session)) { this.listRequest++; this.loading = false; this.history = []; this.page = 0; this.total = 0; this.hasMore = false }
      return result
    },
    async getHistoryListApi(page = 1, pageSize = 10) {
      if (this.loading) return { success: false, busy: true }
      const user = useUserStore(), session = user.captureSession()
      const version = ++this.listRequest
      this.loading = true; this.error = ''
      if (page === 1) { this.history = []; this.page = 0; this.total = 0; this.hasMore = false }
      try {
        const result = await user.authenticatedRequest({ method: 'get', url: '/api/news/history/list', params: { page, pageSize } })
        if (!user.isCurrentSession(session) || version !== this.listRequest) return { success: false, stale: true }
        if (!result.success) { this.error = result.message; return result }
        const data = readPage(result.data)
        this.history = page === 1 ? data.list : [...this.history, ...data.list.filter((item) => !this.history.some((old) => old.id === item.id))]
        this.total = data.total; this.hasMore = data.hasMore; this.page = page
        return result
      } catch {
        if (user.isCurrentSession(session) && version === this.listRequest) this.error = '历史列表格式不正确，请重试'
        return { success: false, message: '历史列表加载失败' }
      } finally { if (user.isCurrentSession(session) && version === this.listRequest) this.loading = false }
    }
  }
})
