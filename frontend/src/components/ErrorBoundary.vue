<template>
  <div v-if="error" class="error-boundary">
    <a-result
      status="error"
      title="页面出现错误"
      :sub-title="error"
    >
      <template #extra>
        <a-button type="primary" @click="handleRetry">重试</a-button>
        <a-button @click="handleGoHome">返回首页</a-button>
      </template>
    </a-result>
  </div>
  <div v-else-if="isLoading" class="loading-container">
    <a-spin size="large" :tip="loadingText">
      <div style="min-height: 400px"></div>
    </a-spin>
  </div>
  <slot v-else />
</template>

<script setup lang="ts">
defineProps<{
  error?: string | null
  isLoading?: boolean
  loadingText?: string
}>()

const emit = defineEmits<{
  retry: []
  goHome: []
}>()

function handleRetry() {
  emit('retry')
}

function handleGoHome() {
  emit('goHome')
}
</script>

<style scoped>
.error-boundary {
  padding: 48px 24px;
}

.loading-container {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 400px;
}
</style>
