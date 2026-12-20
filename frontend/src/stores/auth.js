import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { login } from '../api/auth.js'
import { clearSession, onSessionChange, readSession, saveSession } from '../utils/session.js'

export const useAuthStore = defineStore('auth', () => {
  const session = ref(readSession())
  onSessionChange((value) => { session.value = value })
  const user = computed(() => session.value?.user ?? null)
  const isAuthenticated = computed(() => Boolean(session.value?.access_token))

  async function signIn(credentials) {
    const data = await login(credentials)
    saveSession(data)
    return data.user
  }

  function signOut() {
    clearSession()
  }

  return { user, isAuthenticated, signIn, signOut }
})
