<template>
  <el-container class="app-layout">
    <el-aside class="sidebar" width="224px">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z" />
            <path d="m4.3 7.6 7.7 4.3 7.7-4.3" />
            <path d="M12 11.9V21" />
          </svg>
        </span>
        <div>
          <div class="brand-name">SmartOps</div>
          <div class="brand-sub">运维风险预判平台</div>
        </div>
      </div>
      <el-menu router :default-active="activeMenu" class="navigation">
        <template v-for="group in navigationGroups" :key="group.title">
          <li
            class="nav-group-title"
            :class="{ expanded: expandedGroups[group.title] }"
            role="button"
            tabindex="0"
            @click="toggleGroup(group.title)"
            @keydown.enter.prevent="toggleGroup(group.title)"
            @keydown.space.prevent="toggleGroup(group.title)"
          >
            <span class="nav-group-label">{{ group.title }}</span>
            <span class="nav-arrow" aria-hidden="true"></span>
          </li>
          <template v-if="expandedGroups[group.title]">
            <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path" class="nav-item">
              <span class="nav-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
                  <path v-for="path in iconPaths[item.icon] || iconPaths.dashboard" :key="path" :d="path" />
                </svg>
              </span>
              <span class="nav-text">{{ item.title }}</span>
            </el-menu-item>
          </template>
        </template>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="page-header">
        <h1>{{ route.meta.title }}</h1>
        <div class="account">
          <span>{{ auth.user?.display_name || auth.user?.username }}</span>
          <el-button text @click="logout">退出登录</el-button>
        </div>
      </el-header>
      <el-main><router-view /></el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { navigationGroups } from '../router/navigation.js'
import { useAuthStore } from '../stores/auth.js'

const iconPaths = {
  dashboard: [
    'M4 5.5A1.5 1.5 0 0 1 5.5 4H10v6H4V5.5Z',
    'M14 4h4.5A1.5 1.5 0 0 1 20 5.5V10h-6V4Z',
    'M4 14h6v6H5.5A1.5 1.5 0 0 1 4 18.5V14Z',
    'M14 14h6v4.5a1.5 1.5 0 0 1-1.5 1.5H14v-6Z',
  ],
  clusters: [
    'M12 3.5 4.5 7.5 12 11.5l7.5-4L12 3.5Z',
    'm4.5 12 7.5 4 7.5-4',
    'm4.5 16.5 7.5 4 7.5-4',
  ],
  nodes: [
    'M5 4.5h14A1.5 1.5 0 0 1 20.5 6v5A1.5 1.5 0 0 1 19 12.5H5A1.5 1.5 0 0 1 3.5 11V6A1.5 1.5 0 0 1 5 4.5Z',
    'M5 15h14a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19v-2.5A1.5 1.5 0 0 1 5 15Z',
    'M7 8.5h.01M7 18.5h.01',
  ],
  template: [
    'M6 4.5h12A1.5 1.5 0 0 1 19.5 6v12a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V6A1.5 1.5 0 0 1 6 4.5Z',
    'M8.5 9h7M8.5 12.5h7M8.5 16h4',
  ],
  alerts: [
    'M18 8.5a6 6 0 0 0-12 0c0 6-2.5 7-2.5 7h17S18 14.5 18 8.5Z',
    'M10 19a2.2 2.2 0 0 0 4 0',
  ],
  rules: [
    'M12 3.5 5 6v5.5c0 4.4 2.9 7.6 7 9 4.1-1.4 7-4.6 7-9V6l-7-2.5Z',
    'm9 12 2.2 2.2L15.5 10',
  ],
  analysis: [
    'M12 3.5 13.8 8l4.7 2-4.7 2L12 16.5 10.2 12 5.5 10l4.7-2L12 3.5Z',
    'M18.5 15.5 19.4 18l2.6.9-2.6.9-.9 2.5-.9-2.5-2.6-.9 2.6-.9.9-2.5Z',
  ],
  knowledge: [
    'M4.5 5.5A2 2 0 0 1 6.5 3.5H19v15H6.5a2 2 0 0 0-2 2v-15Z',
    'M4.5 18.5A2 2 0 0 1 6.5 16.5H19v4H6.5a2 2 0 0 1-2-2Z',
    'M8.5 8h6M8.5 11.5h4.5',
  ],
  models: [
    'M7 4.5v5M7 14.5v5M4 7a3 3 0 0 1 6 0v4H4V7ZM17 9.5v-5M17 19.5v-5M14 17a3 3 0 0 1 6 0v-4h-6v4Z',
    'M7 14.5a3 3 0 1 0 6 0v-4',
  ],
  settings: [
    'M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z',
    'M19.4 13.5a7.7 7.7 0 0 0 0-3l1.6-1.2-1.9-3.2-1.9.8a7.4 7.4 0 0 0-2.6-1.5L14.3 3h-4.6l-.3 2.4A7.4 7.4 0 0 0 6.8 6.9l-1.9-.8-1.9 3.2 1.6 1.2a7.7 7.7 0 0 0 0 3l-1.6 1.2 1.9 3.2 1.9-.8a7.4 7.4 0 0 0 2.6 1.5l.3 2.4h4.6l.3-2.4a7.4 7.4 0 0 0 2.6-1.5l1.9.8 1.9-3.2-1.6-1.2Z',
  ],
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const activeMenu = computed(() => '/' + route.path.split('/')[1])
const expandedGroups = reactive(
  Object.fromEntries(navigationGroups.map((group) => [group.title, true])),
)

function toggleGroup(title) {
  expandedGroups[title] = !expandedGroups[title]
}

function logout() {
  auth.signOut()
  void router.replace('/login')
}
</script>

<style scoped>
.app-layout { min-height: 100vh; }
.sidebar {
  display: flex;
  flex-direction: column;
  background: linear-gradient(180deg, #22394d 0%, #1b2e42 48%, #17283b 100%);
  box-shadow: 2px 0 12px rgba(10, 24, 39, 0.18);
  overflow: hidden;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 22px 20px 18px;
  color: #ffffff;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
.brand-mark {
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 9px;
  color: #9ecbff;
  background: rgba(126, 184, 255, 0.12);
  border: 1px solid rgba(154, 201, 255, 0.2);
}
.brand-mark svg { width: 20px; height: 20px; }
.brand-name { font-size: 21px; font-weight: 700; letter-spacing: 0.2px; line-height: 1.1; }
.brand-sub { margin-top: 5px; color: #8ea6bc; font-size: 11px; font-weight: 400; letter-spacing: 0.5px; }
.navigation {
  flex: 1;
  overflow-y: auto;
  border-right: none;
  padding: 8px 0 18px;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #b7c8da;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.06);
  --el-menu-active-color: #ffffff;
  --el-menu-item-height: 42px;
  --el-menu-base-level-padding: 20px;
}
.navigation::-webkit-scrollbar { width: 4px; }
.navigation::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.12); border-radius: 4px; }
.navigation :deep(.el-menu-item) {
  height: 42px;
  line-height: 42px;
  margin: 2px 10px;
  padding-left: 18px !important;
  border-radius: 8px;
  color: #b7c8da;
  font-size: 14px;
  transition: background 0.16s ease, color 0.16s ease;
}
.navigation :deep(.el-menu-item:hover) {
  background: rgba(255, 255, 255, 0.06);
  color: #eaf3ff;
}
.navigation :deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(102, 164, 230, 0.24), rgba(102, 164, 230, 0.08));
  color: #ffffff;
  font-weight: 600;
  box-shadow: inset 2px 0 0 #79b8ff;
}
.nav-icon {
  width: 18px;
  height: 18px;
  margin-right: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #8fa9c2;
  transition: color 0.16s ease;
}
.nav-icon svg { width: 17px; height: 17px; }
.navigation :deep(.el-menu-item:hover) .nav-icon { color: #cfe3f8; }
.navigation :deep(.el-menu-item.is-active) .nav-icon { color: #9ecbff; }
.nav-text { font-weight: inherit; }
.nav-group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 20px 7px;
  color: #7f98b0;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.8px;
  list-style: none;
  cursor: pointer;
  user-select: none;
  transition: color 0.16s ease;
}
.nav-group-title:hover { color: #d6e5f5; }
.nav-group-title:first-child { padding-top: 8px; }
.nav-group-label { line-height: 1.4; }
.nav-arrow {
  width: 6px;
  height: 6px;
  margin-right: 2px;
  border-right: 1.5px solid currentColor;
  border-bottom: 1.5px solid currentColor;
  transform: rotate(45deg) translateY(-1px);
  opacity: 0.72;
  transition: transform 0.2s ease, opacity 0.2s ease;
}
.nav-group-title.expanded .nav-arrow { transform: rotate(-135deg) translateY(-1px); opacity: 0.9; }
.page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; background: white; border-bottom: 1px solid #e5eaf1; }
h1 { font-size: 18px; margin: 0; }
.account { display: flex; align-items: center; gap: 12px; }
@media (max-width: 640px) {
  .sidebar { width: 148px !important; }
  .brand { padding: 18px 12px 14px; gap: 8px; }
  .brand-mark { width: 28px; height: 28px; }
  .brand-name { font-size: 18px; }
  .brand-sub { font-size: 10px; }
  .nav-group-title { padding: 14px 12px 6px; }
  .navigation :deep(.el-menu-item) { margin: 2px 6px; padding-left: 12px !important; }
  .nav-icon { margin-right: 8px; }
  .page-header { padding: 0 12px; }
  .account { gap: 0; font-size: 12px; }
}
</style>
