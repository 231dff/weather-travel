<template>
  <div id="app">
    <a-layout style="min-height: 100vh">
      <a-layout-header style="background: #001529; padding: 0 50px; display: flex; justify-content: space-between; align-items: center">
        <div style="color: white; font-size: 24px; font-weight: bold">
          {{ $t('app.title') }}
        </div>
        <a-select
          v-model:value="currentLocale"
          size="small"
          style="width: 100px"
          :options="localeOptions"
          @change="onLocaleChange"
        />
      </a-layout-header>
      <a-layout-content style="padding: 24px">
        <router-view />
      </a-layout-content>
      <a-layout-footer style="text-align: center">
        {{ $t('app.footer') }}
      </a-layout-footer>
    </a-layout>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

const { locale } = useI18n()
const currentLocale = ref(locale.value)

const localeOptions = [
  { label: '中文', value: 'zh-CN' },
  { label: 'English', value: 'en-US' },
]

function onLocaleChange(val: string) {
  locale.value = val
}
</script>

<style>
#app {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial,
    'Noto Sans', sans-serif;
}
</style>

