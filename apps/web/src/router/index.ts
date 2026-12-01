import { createRouter, createWebHistory } from 'vue-router'
import { useAppStore } from '@/stores/app'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/setup', name: 'setup', component: () => import('@/views/SetupView.vue') },
    { path: '/', name: 'home', component: () => import('@/views/PersonaListView.vue') },
    { path: '/persona/:id', name: 'persona', component: () => import('@/views/PersonaView.vue') },
    {
      path: '/chat/:conversationId',
      name: 'chat',
      component: () => import('@/views/ChatView.vue'),
    },
  ],
})

// 未完成首次向导（或后端不可达）时一律回到向导页
router.beforeEach(async (to) => {
  if (to.name === 'setup') return true
  const app = useAppStore()
  try {
    await app.loadStatus()
  } catch {
    return { name: 'setup' }
  }
  return app.isReady() ? true : { name: 'setup' }
})
