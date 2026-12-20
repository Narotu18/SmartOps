<template>
  <main class="login-page">
    <el-card class="login-card" shadow="never">
      <div class="login-brand">SmartOps</div>
      <h1>运维风险预判平台</h1>
      <p>使用您的运维账号安全登录</p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" autocomplete="username" :maxlength="64" placeholder="请输入用户名" :disabled="submitting" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" autocomplete="current-password" show-password :maxlength="128" placeholder="请输入密码" :disabled="submitting" />
        </el-form-item>
        <el-button class="login-button" type="primary" native-type="submit" :loading="submitting">登录</el-button>
      </el-form>
    </el-card>
  </main>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth.js'
import { safeRedirect } from '../router/navigation.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const formRef = ref()
const submitting = ref(false)
const form = reactive({ username: '', password: '' })
const rules = {
  username: [{ required: true, whitespace: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function submit() {
  if (submitting.value || !await formRef.value.validate().catch(() => false)) return
  submitting.value = true
  try {
    await auth.signIn({ username: form.username.trim(), password: form.password })
    await router.replace(safeRedirect(route.query.redirect))
  } catch {
    form.password = ''
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.login-page { min-height: 100vh; display: grid; place-items: center; padding: 24px; background: linear-gradient(135deg, #102138, #214a74); }
.login-card { width: min(100%, 420px); border-radius: 16px; padding: 24px; }
.login-brand { font-size: 32px; font-weight: 750; color: #165dff; letter-spacing: 1px; }
h1 { margin: 12px 0; font-size: 22px; }
p { color: #6b7789; margin-bottom: 28px; }
.login-button { width: 100%; margin-top: 12px; }
</style>
