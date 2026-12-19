import { clearSession } from '../lib/session'
import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api', timeout: 15000 })

// 请求拦截：附带 JWT（M6.1）
http.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

let redirecting = false

http.interceptors.response.use(
  response => {
    const body = response.data
    if (body?.code === 0) return body
    const error = new Error(body?.message || '接口返回异常，请稍后重试')
    ElMessage.error({ message: error.message, grouping: true })
    return Promise.reject(error)
  },
  error => {
    if (axios.isCancel(error)) return Promise.reject(error)
    if (error.response?.status === 401 && location.pathname !== '/login') {
      if (!redirecting) {
        redirecting = true
        clearSession()
        location.replace('/login?redirect=' + encodeURIComponent(location.pathname + location.search))
      }
    } else {
      const message = error.response?.data?.message ||
        (error.code === 'ECONNABORTED' ? '请求超时，请重试' : '请求失败，请检查服务连接')
      ElMessage.error({ message, grouping: true })
    }
    return Promise.reject(error)
  },
)

export default {
  // 鉴权（M6.1）
  login: (payload) => http.post('/auth/login', payload),
  register: (payload) => http.post('/auth/register', payload),
  // 曲线与元数据
  maturities: () => http.get('/maturities'),
  curveDaily: (maturity, from, to) => http.get('/curve/daily', { params: { maturity, from, to } }),
  curveShape: (from, to) => http.get('/curve/shape', { params: { from, to } }),
  snapshot: () => http.get('/curve/snapshot'),
  correlation: (window = 60) => http.get('/analysis/correlation', { params: { window } }),
  ranking: (window = 5) => http.get('/analysis/ranking', { params: { window } }),
  // 模型与预测
  models: () => http.get('/models'),
  predict: (payload) => http.post('/predict', payload),
  // 实验
  experiments: () => http.get('/experiments'),
  experiment: (id) => http.get(`/experiments/${id}`),
  dmMatrix: (id) => http.get(`/experiments/${id}/dm-matrix`),
  // 管理
  dataUpdate: () => http.post('/admin/data/update'),
  tasks: (limit = 20) => http.get('/admin/tasks', { params: { limit } }),
  modelActivate: (id) => http.post(`/admin/models/${id}/activate`),
  modelDeactivate: (id) => http.post(`/admin/models/${id}/deactivate`),
}
