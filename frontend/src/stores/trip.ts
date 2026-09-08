import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { TripPlan, TripFormData } from '@/types'
import { generateTripPlan } from '@/services/api'

/**
 * 旅行计划状态管理
 */
export const useTripStore = defineStore('trip', () => {
  // ---- 状态 ----
  const plan = ref<TripPlan | null>(null)
  const isLoading = ref(false)
  const error = ref<string | null>(null)
  const progress = ref<string>('') // Agent 进度文本

  // ---- 计算属性 ----
  function hasPlan(): boolean {
    return plan.value !== null
  }

  // ---- 操作 ----
  async function submitPlanRequest(formData: TripFormData): Promise<void> {
    isLoading.value = true
    error.value = null
    progress.value = '正在初始化...'

    try {
      progress.value = '正在搜索景点...'
      const response = await generateTripPlan(formData)

      if (response.success && response.data) {
        plan.value = response.data
        // 同时存入 sessionStorage 作为简单持久化
        sessionStorage.setItem('tripPlanData', JSON.stringify(response.data))
        progress.value = '计划生成完成！'
      } else {
        error.value = response.message || '生成失败'
      }
    } catch (e: any) {
      error.value = e.message || '网络请求失败，请检查网络连接后重试'
    } finally {
      isLoading.value = false
      progress.value = ''
    }
  }

  async function resubmit() {
    // 从 sessionStorage 恢复 plan，然后 resubmit
    const cached = sessionStorage.getItem('lastFormData')
    if (cached) {
      const formData: TripFormData = JSON.parse(cached)
      await submitPlanRequest(formData)
    }
  }

  function loadFromCache(): boolean {
    const cached = sessionStorage.getItem('tripPlanData')
    if (cached) {
      try {
        plan.value = JSON.parse(cached)
        return true
      } catch {
        sessionStorage.removeItem('tripPlanData')
      }
    }
    return false
  }

  function clearPlan(): void {
    plan.value = null
    error.value = null
    progress.value = ''
    sessionStorage.removeItem('tripPlanData')
    sessionStorage.removeItem('lastFormData')
  }

  function saveFormData(formData: TripFormData): void {
    sessionStorage.setItem('lastFormData', JSON.stringify(formData))
  }

  return {
    plan,
    isLoading,
    error,
    progress,
    hasPlan,
    submitPlanRequest,
    resubmit,
    loadFromCache,
    clearPlan,
    saveFormData,
  }
})
