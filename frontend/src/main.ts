import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import { createPinia } from 'pinia'
import Antd from 'ant-design-vue'
import 'ant-design-vue/dist/reset.css'
import App from './App.vue'
import Home from './views/Home.vue'
import Result from './views/Result.vue'
import i18n from './locales'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'Home',
      component: Home,
    },
    {
      path: '/result',
      name: 'Result',
      component: Result,
      meta: { requiresPlan: true },
    },
  ],
})

// 导航守卫：如果 result 页没有 trip plan 数据，重定向回首页
router.beforeEach((to, _from, next) => {
  if (to.meta.requiresPlan) {
    const hasPlan = sessionStorage.getItem('tripPlan')
    if (!hasPlan) {
      next({ name: 'Home', query: { redirect: 'no_data' } })
      return
    }
  }
  next()
})

const app = createApp(App)
const pinia = createPinia()

app.use(router)
app.use(pinia)
app.use(Antd)
app.use(i18n)

app.mount('#app')
