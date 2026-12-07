/** 新闻失败后手动重试，使用请求代次隔离分类与详情。 */
import { defineStore } from 'pinia'
import { request, readPage, errorMessage } from '../../services/api.js'
export const useNewsStore = defineStore('news', {
  state: () => ({
    categories: [], currentCategory: null, categoriesLoading: false, categoriesError: '', categoriesRequest: 0,
    newsList: [], page: 0, total: 0, hasMore: false, loading: false, refreshing: false, finished: false, listError: '',
    newsDetail: {}, detailLoading: false, detailError: '', detailStatus: null, listRequest: 0, detailRequest: 0
  }),
  actions: {
    async getCategories() {
      const version = ++this.categoriesRequest
      this.categoriesLoading = true; this.categoriesError = ''
      try {
        const body = await request({ url: '/api/news/categories', method: 'get' })
        if (version !== this.categoriesRequest) return false
        if (!Array.isArray(body.data)) throw new Error('分类响应错误')
        this.categories = body.data
        if (!this.categories.some((item) => item.id === this.currentCategory)) this.selectCategory(this.categories[0]?.id ?? null)
        return true
      } catch (error) {
        if (version !== this.categoriesRequest) return false
        this.categories = []; this.selectCategory(null)
        this.categoriesError = errorMessage(error, '分类加载失败，请重试')
        return false
      } finally { if (version === this.categoriesRequest) this.categoriesLoading = false }
    },
    selectCategory(id) {
      this.listRequest++; this.currentCategory = id; this.newsList = []; this.page = 0
      this.total = 0; this.hasMore = false; this.finished = false; this.loading = false; this.refreshing = false; this.listError = ''
    },
    async changeCategory(id) {
      if (id !== this.currentCategory) this.selectCategory(id)
      return this.getNewsList(true)
    },
    async getNewsList(refresh = false) {
      if (!this.currentCategory || (this.loading && !refresh)) return { success: false, busy: true }
      if (!refresh && this.page > 0 && !this.hasMore) return { success: true }
      const version = ++this.listRequest, categoryId = this.currentCategory, page = refresh ? 1 : this.page + 1
      this.loading = true; this.refreshing = refresh; this.listError = ''
      if (refresh) { this.newsList = []; this.page = 0; this.total = 0; this.hasMore = false }
      try {
        const body = await request({ url: '/api/news/list', method: 'get', params: { categoryId, page, pageSize: 10 } })
        if (version !== this.listRequest) return { success: false, stale: true }
        const data = readPage(body.data)
        this.newsList = refresh ? data.list : [...this.newsList, ...data.list.filter((item) => !this.newsList.some((old) => old.id === item.id))]
        this.page = page; this.total = data.total; this.hasMore = data.hasMore; this.finished = !data.hasMore
        return { success: true }
      } catch (error) {
        if (version === this.listRequest) this.listError = errorMessage(error, '新闻列表加载失败，请重试')
        return { success: false }
      } finally { if (version === this.listRequest) { this.loading = false; this.refreshing = false } }
    },
    invalidateDetail() {
      this.detailRequest++; this.newsDetail = {}; this.detailLoading = false; this.detailError = ''; this.detailStatus = null
    },
    async getNewsDetail(id) {
      this.invalidateDetail()
      const version = this.detailRequest
      if (!Number.isInteger(id) || id < 1 || id > 2147483647) { this.detailError = '新闻编号不符合要求'; this.detailStatus = 422; return { success: false } }
      this.detailLoading = true
      try {
        const body = await request({ url: '/api/news/detail', method: 'get', params: { id } })
        if (version !== this.detailRequest) return { success: false, stale: true }
        if (body.data?.id !== id || typeof body.data?.content !== 'string') throw new Error('详情响应错误')
        this.newsDetail = body.data
        return { success: true, data: body.data }
      } catch (error) {
        if (version === this.detailRequest) { this.detailError = errorMessage(error, '详情加载失败，请重试'); this.detailStatus = error.response?.status ?? null }
        return { success: false }
      } finally { if (version === this.detailRequest) this.detailLoading = false }
    },
    getCategoryName(id) { return this.categories.find((item) => item.id === id)?.name || '未知分类' }
  }
})
