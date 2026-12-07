/** 身份切换清除私人状态，纪元阻止退出后旧请求回写。 */
import { defineStore } from 'pinia'
import { request, errorMessage } from '../services/api.js'
import { useFavoriteStore } from './modules/favorite.js'
import { useHistoryStore } from './modules/history.js'
export const useUserStore = defineStore('user', {
  state: () => ({ userInfo: null, token: '', isLogin: false, sessionVersion: 0, authAttempt: 0 }),
  getters: {
    getUserInfo: (s) => s.userInfo, getToken: (s) => s.token,
    getLoginStatus: (s) => Boolean(s.token && s.isLogin), getUserBio: (s) => s.userInfo?.bio || ''
  },
  actions: {
    captureSession() { return { token: this.token, version: this.sessionVersion } },
    isCurrentSession(s) { return s.token === this.token && s.version === this.sessionVersion },
    resetPrivateState() {
      useFavoriteStore().$reset()
      useHistoryStore().$reset()
      for (const key of ['news_favorites', 'news_history', 'user', 'user-store']) {
        try { localStorage.removeItem(key) } catch { /* 存储不可用时仍清除内存身份。 */ }
      }
    },
    logout() {
      this.sessionVersion++
      this.authAttempt++
      this.token = ''; this.userInfo = null; this.isLogin = false
      this.resetPrivateState()
    },
    async authenticate(kind, data) {
      const attempt = ++this.authAttempt
      const session = this.captureSession()
      try {
        const body = await request({ method: 'post', url: `/api/user/${kind}`, data: { username: data.username, password: data.password } })
        if (attempt !== this.authAttempt || !this.isCurrentSession(session)) return { success: false, stale: true, message: '登录状态已变化，请重试' }
        if (typeof body.data?.token !== 'string' || !body.data.token || !Number.isInteger(body.data?.userInfo?.id)) throw new Error('身份响应格式不正确')
        this.resetPrivateState()
        this.sessionVersion++
        this.token = body.data.token; this.userInfo = body.data.userInfo; this.isLogin = true
        return { success: true, message: kind === 'login' ? '登录成功' : '注册成功' }
      } catch (error) { return { success: false, message: errorMessage(error, kind === 'login' ? '登录失败' : '注册失败') } }
    },
    login(data) { return this.authenticate('login', data) },
    register(data) { return this.authenticate('register', data) },
    /** 只供受保护的应用接口使用，不影响登录失败的 401。 */
    async authenticatedRequest(config) {
      const session = this.captureSession()
      if (!session.token) { this.logout(); return { success: false, needReLogin: true, message: '请登录或重新登录' } }
      try {
        const body = await request({ ...config, headers: { Authorization: `Bearer ${session.token}` } })
        if (!this.isCurrentSession(session)) return { success: false, stale: true, message: '登录状态已变化，请重试' }
        return { success: true, data: body.data, message: body.message }
      } catch (error) {
        if (!this.isCurrentSession(session)) return { success: false, stale: true, message: '登录状态已变化，请重试' }
        if (error.response?.status === 401) { this.logout(); return { success: false, needReLogin: true, message: '请登录或重新登录' } }
        return { success: false, status: error.response?.status, message: errorMessage(error) }
      }
    },
    async getUserInfoDetail() {
      const session = this.captureSession()
      const result = await this.authenticatedRequest({ method: 'get', url: '/api/user/info' })
      if (result.success && this.isCurrentSession(session)) {
        if (!Number.isInteger(result.data?.id)) return { success: false, message: '用户资料格式不正确，请重试' }
        this.userInfo = result.data; this.isLogin = true
      }
      return result
    },
    async updateUserBio(bio) {
      const session = this.captureSession()
      const result = await this.authenticatedRequest({ method: 'put', url: '/api/user/update', data: { bio } })
      if (result.success && this.isCurrentSession(session)) {
        if (!Number.isInteger(result.data?.id)) return { success: false, message: '用户资料格式不正确，请刷新确认' }
        this.userInfo = result.data
      }
      return result
    },
    async updatePassword(oldPassword, newPassword) {
      const session = this.captureSession()
      const result = await this.authenticatedRequest({ method: 'put', url: '/api/user/password', data: { oldPassword, newPassword } })
      if (result.success && this.isCurrentSession(session)) { this.logout(); return { success: true, needReLogin: true, message: '密码修改成功，请重新登录' } }
      return result
    }
  },
  persist: { key: 'newsmind-user-v1', storage: typeof localStorage === 'undefined' ? undefined : localStorage, pick: ['token', 'userInfo', 'isLogin'] }
})
