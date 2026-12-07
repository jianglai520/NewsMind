/** 开发走 Vite 代理，部署设置应用后端地址（不包含 /api），禁止配置模型密钥。 */
export const apiConfig = { baseURL: (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '') }
