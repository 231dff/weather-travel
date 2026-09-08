<template>
  <div class="sse-progress">
    <a-steps :current="currentStep" size="small" direction="vertical">
      <a-step
        v-for="step in steps"
        :key="step.key"
        :title="step.title"
        :description="step.description"
        :status="step.status"
      />
    </a-steps>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

interface StepState {
  key: string
  title: string
  description: string
  status: 'wait' | 'process' | 'finish' | 'error'
}

const props = defineProps<{
  events: Array<{ step: string; status: string; message: string }>
}>()

const steps = ref<StepState[]>([
  { key: 'attractions', title: '搜索景点', description: '等待中...', status: 'wait' },
  { key: 'weather', title: '查询天气', description: '等待中...', status: 'wait' },
  { key: 'hotels', title: '搜索酒店', description: '等待中...', status: 'wait' },
  { key: 'planning', title: '生成计划', description: '等待中...', status: 'wait' },
])

const currentStep = ref(0)

watch(
  () => props.events,
  (events) => {
    for (const event of events) {
      const idx = steps.value.findIndex((s) => s.key === event.step)
      if (idx === -1) continue

      if (event.status === 'running') {
        steps.value[idx].status = 'process'
        steps.value[idx].description = event.message
        currentStep.value = idx
      } else if (event.status === 'completed') {
        steps.value[idx].status = 'finish'
        steps.value[idx].description = event.message || '完成'
        currentStep.value = idx + 1
      } else if (event.status === 'error') {
        steps.value[idx].status = 'error'
        steps.value[idx].description = event.message
      }
    }
  },
  { deep: true }
)
</script>

<style scoped>
.sse-progress {
  padding: 24px;
  max-width: 400px;
  margin: 0 auto;
}
</style>
