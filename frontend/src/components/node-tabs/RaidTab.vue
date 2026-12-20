<template>
  <section v-loading="loading" class="raid-tab">
    <div class="tab-toolbar">
      <div v-if="data" class="toolbar-info">
        <span class="toolbar-caption">采集时间：{{ formatDateTime(data.collected_at) }}</span>
        <el-tag
          :color="RAID_HEALTH_COLORS[data.health] || '#86909c'"
          effect="dark"
          class="solid-tag"
        >
          {{ RAID_HEALTH_LABELS[data.health] || data.health }}
        </el-tag>
      </div>
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="tab-alert" />

    <template v-if="data">
      <div class="raid-stats">
        <div v-for="item in counters" :key="item.key" class="stat-card">
          <span class="stat-label">{{ item.label }}</span>
          <span class="stat-value" :class="statTone(item.key, data[item.key])">
            {{ formatNumber(data[item.key]) }}
          </span>
        </div>
      </div>

      <el-empty v-if="!loading && !data.controllers.length" description="暂无RAID控制器" :image-size="70" />

      <section v-for="controller in data.controllers" :key="controller.id" class="panel controller-card">
        <header class="panel-header">
          <h3>控制器 {{ controller.controller_index }} <span class="tool-tag">{{ controller.tool }}</span></h3>
          <el-tag v-if="controller.status" type="info" effect="plain">{{ controller.status }}</el-tag>
        </header>
        <div class="info-grid">
          <div v-for="field in controllerFields" :key="field.key" class="info-item">
            <span class="info-label">{{ field.label }}</span>
            <span class="info-value">{{ controller[field.key] ?? '—' }}</span>
          </div>
        </div>

        <h4 class="sub-title">虚拟盘</h4>
        <el-table :data="controller.virtual_disks" border stripe>
          <template #empty><el-empty description="暂无虚拟盘" :image-size="60" /></template>
          <el-table-column v-for="field in vdFields" :key="field.key" :prop="field.key" :label="field.label" min-width="130" show-overflow-tooltip />
        </el-table>

        <h4 class="sub-title">物理盘</h4>
        <el-table :data="controller.physical_disks" border stripe>
          <template #empty><el-empty description="暂无物理盘" :image-size="60" /></template>
          <el-table-column v-for="field in pdFields" :key="field.key" :label="field.label" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ field.key === 'predictive_failure' ? (row[field.key] == null ? '—' : row[field.key] ? '是' : '否') : row[field.key] ?? '—' }}</template>
          </el-table-column>
        </el-table>
      </section>
    </template>
    <el-empty v-else-if="!loading && !error" description="暂无RAID数据" />
  </section>
</template>

<script setup>
import { watch } from 'vue'
import { getNodeRaid } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import { formatDateTime, formatNumber, RAID_HEALTH_COLORS, RAID_HEALTH_LABELS } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const { data, loading, error, load, reset } = useAsyncResource(getNodeRaid)
const fields = (entries) => entries.map(([key, label]) => ({ key, label }))
const counters = fields([['vd_total', '虚拟盘总数'], ['pd_total', '物理盘总数'], ['pd_failed', '故障物理盘'], ['pd_predictive_failure', '预测故障'], ['vd_degraded', '降级虚拟盘'], ['vd_offline', '离线虚拟盘']])
const controllerFields = fields([['model', '型号'], ['vendor', '厂商'], ['serial', '序列号'], ['firmware_version', '固件'], ['driver_version', '驱动'], ['temperature_c', '温度(℃)'], ['cache_mode', '缓存模式'], ['battery_state', '电池'], ['vd_count', '虚拟盘数'], ['pd_count', '物理盘数']])
const vdFields = fields([['name', '名称'], ['raid_level', '级别'], ['capacity_gb', '容量 GB'], ['state', '状态'], ['bg_progress_pct', '后台进度 %'], ['consistency_check', '一致性检查']])
const pdFields = fields([['slot_id', '槽位'], ['pd_id', '物理盘ID'], ['media_type', '介质'], ['capacity_gb', '容量 GB'], ['state', '状态'], ['smart_status', 'SMART'], ['predictive_failure', '预测故障'], ['media_error_count', '介质错误'], ['rebuild_pct', '重建进度 %'], ['temperature_c', '温度 ℃']])

function statTone(key, value) {
  if (!['pd_failed', 'pd_predictive_failure', 'vd_degraded', 'vd_offline'].includes(key)) return ''
  return Number(value) > 0 ? 'error-text' : ''
}

const refresh = () => load(props.nodeId)
watch(
  () => props.nodeId,
  () => {
    reset()
    refresh()
  },
  { immediate: true },
)
</script>

<style scoped>
.raid-tab {
  min-height: 260px;
}

.tab-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.toolbar-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.toolbar-caption {
  color: #86909c;
  font-size: 13px;
}

.tab-alert {
  margin-bottom: 16px;
}

.raid-stats {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.stat-label {
  color: #86909c;
  font-size: 12px;
}

.stat-value {
  color: #1d2129;
  font-size: 22px;
  font-weight: 600;
  line-height: 1.1;
}

.error-text {
  color: #f53f3f;
}

.panel {
  margin-bottom: 16px;
  padding: 16px 18px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fff;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.panel-header h3 {
  margin: 0;
  color: #1d2129;
  font-size: 15px;
  font-weight: 600;
}

.tool-tag {
  margin-left: 6px;
  color: #86909c;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  font-weight: 400;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px 20px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.info-label {
  color: #86909c;
  font-size: 12px;
}

.info-value {
  color: #1d2129;
  font-size: 14px;
  line-height: 20px;
  word-break: break-word;
}

.sub-title {
  margin: 18px 0 10px;
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.solid-tag {
  border: none;
  color: #fff;
}

@media (max-width: 1200px) {
  .raid-stats {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .info-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .raid-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .info-grid {
    grid-template-columns: 1fr;
  }
}
</style>
