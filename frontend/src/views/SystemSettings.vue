<template>
  <div class="system-settings-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">系统设置</h2>
        <p class="page-subtitle">维护系统参数、告警机器人与静默规则；配置保存后是否生效取决于对应服务读取</p>
      </div>
    </div>
    <el-alert v-if="!store.canOperate" type="info" show-icon title="当前用户仅可查看配置，无提交权限。" :closable="false" class="page-alert" />
    <el-card shadow="never" class="content-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="系统配置" name="configs" lazy><SystemConfigTab /></el-tab-pane>
        <el-tab-pane label="告警机器人" name="robots" lazy><RobotTab /></el-tab-pane>
        <el-tab-pane label="告警静默" name="silences" lazy><SilenceTab /></el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useUserStore } from '../stores/user.js'
import SystemConfigTab from '../components/SystemConfigTab.vue'
import RobotTab from '../components/RobotTab.vue'
import SilenceTab from '../components/SilenceTab.vue'
const activeTab = ref('configs')
const store = useUserStore()
</script>

<style scoped>
.system-settings-page {
  padding: 20px;
  --el-color-success: #00b42a;
  --el-color-warning: #ff7d00;
  --el-color-danger: #f53f3f;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: #1d2129;
}

.page-subtitle {
  margin: 6px 0 0;
  color: #86909c;
  font-size: 13px;
}

.page-alert {
  margin-bottom: 16px;
}

.content-card {
  min-height: 360px;
}

.content-card :deep(.el-tabs__header) {
  margin-bottom: 16px;
}

.content-card :deep(.el-select) {
  min-width: 140px;
}
</style>
