<template>
  <div class="node-detail-page">
    <div class="page-header">
      <div class="header-left">
        <el-button link type="primary" class="back-link" @click="goBack">← 返回节点列表</el-button>
        <span class="header-divider" />
        <h2 class="page-title">节点详情</h2>
        <el-tag v-if="nodeId" type="info" effect="plain" round>节点 ID：{{ nodeId }}</el-tag>
      </div>
      <div class="header-right">
        <span class="header-hint">查看节点资产信息、性能指标、服务状态与事件记录</span>
        <el-button type="primary" plain size="small" :disabled="!nodeId" @click="goAnalysis">智能分析</el-button>
        <el-button link type="primary" @click="goPolicies">管理采集模板</el-button>
      </div>
    </div>

    <el-empty v-if="!nodeId" description="无效的节点ID" />

    <el-card v-else shadow="never" class="detail-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="总览" name="overview" lazy>
          <OverviewTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="性能指标" name="metrics" lazy>
          <MetricsTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="RAID" name="raid" lazy>
          <RaidTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="服务状态" name="services" lazy>
          <ServicesTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="内核事件" name="kernel-events" lazy>
          <KernelEventsTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="IPMI 硬件事件" name="ipmi-events" lazy>
          <IpmiEventsTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="自定义采集结果" name="custom-outputs" lazy>
          <CustomOutputsTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="采集记录" name="collect-runs" lazy>
          <CollectRunsTab :node-id="nodeId" />
        </el-tab-pane>
        <el-tab-pane label="风险事件" name="risk-events" lazy>
          <RiskEventsTab :node-id="nodeId" />
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import CollectRunsTab from '../components/node-tabs/CollectRunsTab.vue'
import CustomOutputsTab from '../components/node-tabs/CustomOutputsTab.vue'
import IpmiEventsTab from '../components/node-tabs/IpmiEventsTab.vue'
import KernelEventsTab from '../components/node-tabs/KernelEventsTab.vue'
import MetricsTab from '../components/node-tabs/MetricsTab.vue'
import OverviewTab from '../components/node-tabs/OverviewTab.vue'
import RaidTab from '../components/node-tabs/RaidTab.vue'
import RiskEventsTab from '../components/node-tabs/RiskEventsTab.vue'
import ServicesTab from '../components/node-tabs/ServicesTab.vue'

const route = useRoute()
const router = useRouter()

const activeTab = ref('overview')

const nodeId = computed(() => {
  const value = Number(route.params.id)
  return Number.isInteger(value) && value > 0 ? value : null
})

function goBack() {
  router.push('/nodes')
}

function goPolicies() {
  router.push('/collect-policies')
}

function goAnalysis() {
  if (!nodeId.value) return
  router.push({ path: '/ai-analysis', query: { node_id: nodeId.value } })
}
</script>

<style scoped>
.node-detail-page {
  padding: 20px;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.back-link {
  padding: 0;
  font-size: 13px;
}

.header-divider {
  width: 1px;
  height: 16px;
  background: #e5e6eb;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: #1d2129;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-hint {
  color: #86909c;
  font-size: 13px;
}

.detail-card {
  min-height: 420px;
}

.detail-card :deep(.el-tabs__header) {
  margin-bottom: 18px;
}
</style>
