import axios from 'axios'
import type { TripFormData, TripPlanResponse, TripPlan } from '@/types'

// 空字符串 = 相对路径，通过 Nginx 代理到后端，避免跨域
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || ''

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 240000, // 4分钟超时（旅行规划 Agent 流水线较慢）
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器
apiClient.interceptors.request.use(
  (config) => {
    console.log('发送请求:', config.method?.toUpperCase(), config.url)
    return config
  },
  (error) => {
    console.error('请求错误:', error)
    return Promise.reject(error)
  }
)

// 响应拦截器
apiClient.interceptors.response.use(
  (response) => {
    console.log('收到响应:', response.status, response.config.url)
    return response
  },
  (error) => {
    console.error('响应错误:', error.response?.status, error.message)
    return Promise.reject(error)
  }
)

/**
 * 生成旅行计划
 */
export async function generateTripPlan(formData: TripFormData): Promise<TripPlanResponse> {
  try {
    const response = await apiClient.post<TripPlanResponse>('/api/trip/plan', formData)
    return response.data
  } catch (error: any) {
    console.error('生成旅行计划失败:', error)
    throw new Error(error.response?.data?.detail || error.message || '生成旅行计划失败')
  }
}

/** SSE 进度事件 */
export interface StepEvent {
  step: string
  status: 'running' | 'completed' | 'error'
  message: string
  detail?: Record<string, any>
}

/**
 * 生成旅行计划（SSE 流式版本）
 *
 * 边生成边推送各步骤进度（景点/天气/酒店/规划），并最终以 `done` 事件
 * 携带完整 TripPlan。比 `/trip/plan` 更早反馈，避免用户长时间无感知等待。
 *
 * @param onStep 每收到一个步骤事件就回调一次（用于更新进度 UI）
 */
export function generateTripPlanStreaming(
  formData: TripFormData,
  onStep: (event: StepEvent) => void
): Promise<TripPlan> {
  return new Promise<TripPlan>((resolve, reject) => {
    // 用相对路径，经 Nginx 代理到后端；后端 SSE 不会受 axios 统一超时限制
    const url = `${API_BASE_URL}/api/trip/plan/stream`
    fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(formData),
    })
      .then((resp) => {
        if (!resp.ok || !resp.body) {
          throw new Error(`请求失败 (HTTP ${resp.status})`)
        }
        const reader = resp.body.getReader()
        const decoder = new TextDecoder('utf-8')
        let buffer = ''

        const pump = (): Promise<void> =>
          reader.read().then(({ done, value }) => {
            if (done) {
              reject(new Error('连接在生成完成前结束'))
              return
            }
            buffer += decoder.decode(value, { stream: true })
            // SSE 事件以空行分隔
            let sep: number
            while ((sep = buffer.indexOf('\n\n')) !== -1) {
              const raw = buffer.slice(0, sep)
              buffer = buffer.slice(sep + 2)
              const dataLine = raw
                .split('\n')
                .find((l) => l.startsWith('data:'))
              if (!dataLine) continue
              const payload = dataLine.slice(5).trim()
              if (!payload) continue
              let event: StepEvent
              try {
                event = JSON.parse(payload)
              } catch {
                continue
              }
              if (event.step === 'error') {
                reject(new Error(event.message || '生成失败'))
                return
              }
              if (event.step === 'done') {
                resolve(event.detail?.plan as TripPlan)
                return
              }
              onStep(event)
            }
            return pump()
          })

        return pump()
      })
      .catch((err) => reject(err))
  })
}

/**
 * 健康检查
 */
export async function healthCheck(): Promise<any> {
  try {
    const response = await apiClient.get('/health')
    return response.data
  } catch (error: any) {
    console.error('健康检查失败:', error)
    throw new Error(error.message || '健康检查失败')
  }
}

export default apiClient

