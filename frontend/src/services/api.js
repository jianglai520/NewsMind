/** 只访问应用后端，不设置 Axios 全局鉴权头。 */
import axios from 'axios'
import { apiConfig } from '../config/api.js'
export const http = axios.create({ baseURL: apiConfig.baseURL, timeout: 15000 })
export async function request(config) {
  const response = await http.request(config)
  if (response.data?.code !== 200) throw new Error('服务返回格式不符合约定')
  return response.data
}
/** 不回显完整 Axios 错误、密码、Token 或内部故障说明。 */
export function errorMessage(error, fallback = '请求失败，请稍后重试') {
  const status = error.response?.status
  if (status === 401) return '请登录或重新登录'
  if (status === 404) return '新闻不存在或不可访问'
  if (status === 422) return '请求参数不符合要求'
  if (!error.response && error.isAxiosError) return '无法连接服务，请确认后端已启动后重试'
  if (status >= 500) return fallback
  return error.response?.data?.message || fallback
}
export function readPage(data) {
  if (!Array.isArray(data?.list) || !Number.isInteger(data.total) || data.total < 0 || typeof data.hasMore !== 'boolean') throw new Error('分页响应格式不正确')
  return data
}
