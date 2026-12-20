import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { onSessionChange, readSession } from '../utils/session.js'

export const useUserStore = defineStore('user', () => {
  const session = ref(readSession())
  onSessionChange((value) => { session.value = value })
  const user = computed(() => session.value?.user ?? null)
  const token = computed(() => session.value?.access_token ?? '')
  const displayName = computed(() => user.value?.display_name || user.value?.username || '未登录')
  const canOperate = computed(() => ['admin', 'operator'].includes(user.value?.role))
  return { user, token, displayName, canOperate }
})
