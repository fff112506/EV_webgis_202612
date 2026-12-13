import axios from 'axios'

const query = new URLSearchParams(window.location.search)
const queryApiBase = query.get('api')

const request = axios.create({
  baseURL: queryApiBase || import.meta.env.VITE_API_BASE_URL || window.location.origin,
  timeout: 5000,
})

request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response) {
      const detail = error.response.data?.detail
      const message = error.response.data?.message || (typeof detail === 'string' ? detail : detail?.message) || '请求失败，请检查参数或服务状态'
      return Promise.reject(new Error(message))
    }

    if (error.request) {
      return Promise.reject(new Error('Network error'))
    }

    return Promise.reject(error)
  },
)

export default request
