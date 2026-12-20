<template>
  <div class="overview-tab">
    <div class="tab-toolbar">
      <span v-if="overview" class="toolbar-caption">
        最近采集时间：{{ formatDateTime(overview.last_collect_at) }}
      </span>
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="tab-alert">
      <template #default>
        <el-button link type="primary" @click="refresh">重试</el-button>
      </template>
    </el-alert>

    <el-alert type="info" show-icon :closable="false" class="source-alert">
      <template #title>数据来源</template>
      本页信息来自最近一次采集执行的只读命令（CPU、内存、文件系统、磁盘 IO、服务、网络、RAID、内核日志）；可在“采集模板”调整采集项，在“采集记录”展开批次查看每条命令与执行结果。
    </el-alert>

    <div v-loading="loading" class="tab-body">
      <el-empty v-if="!loading && !error && !overview" description="暂无节点总览数据" />
      <template v-else-if="overview">
        <section class="overview-hero">
          <div class="hero-main">
            <div class="hero-title">
              <span class="hero-hostname">{{ overview.hostname }}</span>
              <el-tag
                :color="NODE_STATUS_COLORS[overview.status] || '#86909c'"
                effect="dark"
                class="solid-tag"
              >
                {{ NODE_STATUS_LABELS[overview.status] || overview.status }}
              </el-tag>
              <el-tag
                :type="overview.monitor_enabled ? 'success' : 'info'"
                effect="plain"
                class="plain-tag"
              >
                {{ overview.monitor_enabled ? '定时采集已开启' : '定时采集已关闭' }}
              </el-tag>
              <el-tag
                v-if="overview.last_collect_status"
                :color="COLLECT_STATUS_COLORS[overview.last_collect_status] || '#86909c'"
                effect="dark"
                class="solid-tag"
              >
                最近采集：{{ COLLECT_STATUS_LABELS[overview.last_collect_status] || overview.last_collect_status }}
              </el-tag>
            </div>
            <div class="hero-meta">
              <span><span class="meta-label">IP</span>{{ overview.ip }}</span>
              <span><span class="meta-label">SSH 账号</span>{{ overview.ssh_user }}</span>
              <span><span class="meta-label">所属集群</span>{{ overview.cluster_name }}（{{ overview.cluster_code }}）</span>
            </div>
          </div>
          <div class="hero-side">
            <div class="hero-side-label">最近采集时间</div>
            <div class="hero-side-value">{{ formatDateTime(overview.last_collect_at) }}</div>
          </div>
        </section>

        <el-alert
          v-if="overview.last_collect_error"
          type="warning"
          show-icon
          :closable="false"
          class="tab-alert"
          :title="`最近采集错误：${overview.last_collect_error}`"
        />

        <section class="panel">
          <header class="panel-header">
            <h3>基本信息</h3>
          </header>
          <div class="info-grid">
            <div class="info-item">
              <span class="info-label">节点 ID</span>
              <span class="info-value">{{ overview.node_id }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">主机名</span>
              <span class="info-value">{{ overview.hostname }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">IP 地址</span>
              <span class="info-value mono">{{ overview.ip }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">SSH 账号</span>
              <span class="info-value">{{ overview.ssh_user }}</span>
            </div>
            <div class="info-item info-wide">
              <span class="info-label">所属集群</span>
              <span class="info-value">{{ overview.cluster_name }}（{{ overview.cluster_code }}）</span>
            </div>
            <div class="info-item">
              <span class="info-label">节点角色</span>
              <span class="info-value">{{ overview.node_role || '—' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">机房</span>
              <span class="info-value">{{ overview.room || '—' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">机架</span>
              <span class="info-value">{{ overview.rack || '—' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">定时采集</span>
              <span class="info-value">{{ overview.monitor_enabled ? '已启用' : '已停用' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">最近采集结果</span>
              <span class="info-value">
                <el-tag
                  v-if="overview.last_collect_status"
                  :color="COLLECT_STATUS_COLORS[overview.last_collect_status] || '#86909c'"
                  effect="dark"
                  class="solid-tag"
                >
                  {{ COLLECT_STATUS_LABELS[overview.last_collect_status] || overview.last_collect_status }}
                </el-tag>
                <span v-else>—</span>
              </span>
            </div>
            <div class="info-item">
              <span class="info-label">最近采集时间</span>
              <span class="info-value">{{ formatDateTime(overview.last_collect_at) }}</span>
            </div>
            <div class="info-item info-wide">
              <span class="info-label">采集错误</span>
              <span class="info-value" :class="{ 'error-text': overview.last_collect_error }">
                {{ overview.last_collect_error || '—' }}
              </span>
            </div>
            <div class="info-item info-wide">
              <span class="info-label">标签</span>
              <span class="info-value">
                <template v-if="overview.tags">
                  <el-tag
                    v-for="tag in splitTags(overview.tags)"
                    :key="tag"
                    type="info"
                    effect="plain"
                    size="small"
                    class="tag-item"
                  >
                    {{ tag }}
                  </el-tag>
                </template>
                <span v-else>—</span>
              </span>
            </div>
          </div>
        </section>

        <div class="summary-grid">
          <section class="panel summary-card">
            <header class="panel-header">
              <h3>风险摘要</h3>
              <span class="panel-caption">最近风险：{{ formatDateTime(overview.risks.last_risk_at) }}</span>
            </header>
            <div class="summary-main">
              <span class="summary-number" :class="{ 'error-text': overview.risks.active_risk_events > 0 }">
                {{ formatNumber(overview.risks.active_risk_events) }}
              </span>
              <span class="summary-unit">个活跃风险事件</span>
            </div>
            <div class="chip-list">
              <el-tag
                v-for="item in riskSeverityStats"
                :key="item.severity"
                :color="item.color"
                effect="dark"
                class="solid-tag"
              >
                {{ item.label }} {{ formatNumber(item.count) }}
              </el-tag>
            </div>
          </section>

          <section class="panel summary-card">
            <header class="panel-header">
              <h3>服务摘要</h3>
              <span class="panel-caption">采集时间：{{ formatDateTime(overview.services.collected_at) }}</span>
            </header>
            <div class="summary-main">
              <span class="summary-number">{{ formatNumber(overview.services.total) }}</span>
              <span class="summary-unit">个服务</span>
            </div>
            <div class="stat-grid">
              <div class="stat-item">
                <span class="stat-label">运行中</span>
                <span class="stat-value success-text">{{ formatNumber(overview.services.running) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">失败</span>
                <span class="stat-value" :class="overview.services.failed > 0 ? 'error-text' : ''">{{ formatNumber(overview.services.failed) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">未运行</span>
                <span class="stat-value">{{ formatNumber(overview.services.inactive) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">关键服务</span>
                <span class="stat-value">{{ formatNumber(overview.services.critical_total) }}</span>
              </div>
              <div class="stat-item stat-warning">
                <span class="stat-label">关键服务异常</span>
                <span class="stat-value" :class="overview.services.critical_not_running > 0 ? 'error-text' : 'success-text'">
                  {{ formatNumber(overview.services.critical_not_running) }}
                </span>
              </div>
            </div>
          </section>

          <section class="panel summary-card">
            <header class="panel-header">
              <h3>内核事件摘要</h3>
              <span class="panel-caption">最近事件：{{ formatDateTime(overview.kernel_events.last_event_at) }}</span>
            </header>
            <div class="summary-main">
              <span class="summary-number">{{ formatNumber(overview.kernel_events.total) }}</span>
              <span class="summary-unit">条内核事件</span>
            </div>
            <div class="chip-list">
              <el-tag
                v-for="item in kernelSeverityStats"
                :key="item.severity"
                :color="item.color"
                effect="dark"
                class="solid-tag"
              >
                {{ item.label }} {{ formatNumber(item.count) }}
              </el-tag>
            </div>
            <div class="chip-list">
              <el-tag
                v-for="item in kernelCategoryStats"
                :key="item.category"
                type="info"
                effect="plain"
                class="category-tag"
              >
                {{ item.label }} {{ formatNumber(item.count) }}
              </el-tag>
            </div>
          </section>
        </div>

        <section class="panel">
          <header class="panel-header">
            <h3>RAID 摘要</h3>
            <el-tag
              :color="RAID_HEALTH_COLORS[overview.raid.health] || '#86909c'"
              effect="dark"
              class="solid-tag"
            >
              {{ RAID_HEALTH_LABELS[overview.raid.health] || overview.raid.health }}
            </el-tag>
          </header>
          <div class="raid-grid">
            <div class="raid-item">
              <span class="info-label">采集时间</span>
              <span class="info-value">{{ formatDateTime(overview.raid.collected_at) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">虚拟盘总数</span>
              <span class="info-value">{{ formatNumber(overview.raid.vd_total) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">物理盘总数</span>
              <span class="info-value">{{ formatNumber(overview.raid.pd_total) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">物理盘故障</span>
              <span class="info-value" :class="overview.raid.pd_failed > 0 ? 'error-text' : ''">{{ formatNumber(overview.raid.pd_failed) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">预测性故障</span>
              <span class="info-value" :class="overview.raid.pd_predictive_failure > 0 ? 'warning-text' : ''">{{ formatNumber(overview.raid.pd_predictive_failure) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">降级虚拟盘</span>
              <span class="info-value" :class="overview.raid.vd_degraded > 0 ? 'error-text' : ''">{{ formatNumber(overview.raid.vd_degraded) }}</span>
            </div>
            <div class="raid-item">
              <span class="info-label">离线虚拟盘</span>
              <span class="info-value" :class="overview.raid.vd_offline > 0 ? 'error-text' : ''">{{ formatNumber(overview.raid.vd_offline) }}</span>
            </div>
          </div>
        </section>

        <section class="section-block">
          <header class="section-title">
            <h3>最新指标快照</h3>
          </header>
          <el-empty v-if="!overview.latest_metrics" description="暂无最新指标快照" />
          <template v-else>
            <div class="metric-summary-grid">
              <section class="panel metric-card">
                <header class="panel-header">
                  <h3>CPU</h3>
                  <span class="panel-caption">{{ formatDateTime(overview.latest_metrics.cpu?.collected_at) }}</span>
                </header>
                <el-empty v-if="!overview.latest_metrics.cpu" description="暂无CPU快照" :image-size="60" />
                <div v-else class="kv-grid">
                  <div class="kv-item">
                    <span class="info-label">CPU 核数</span>
                    <span class="info-value">{{ formatNumber(overview.latest_metrics.cpu.cpu_cores) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">用户态</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.cpu.user_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">系统态</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.cpu.sys_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">IO 等待</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.cpu.iowait_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">空闲</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.cpu.idle_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">被窃取</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.cpu.steal_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">运行进程</span>
                    <span class="info-value">{{ formatNumber(overview.latest_metrics.cpu.procs_running) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">阻塞进程</span>
                    <span class="info-value">{{ formatNumber(overview.latest_metrics.cpu.procs_blocked) }}</span>
                  </div>
                  <div class="kv-item kv-wide">
                    <span class="info-label">负载（1 / 5 / 15 分钟）</span>
                    <span class="info-value">
                      {{ formatNumber(overview.latest_metrics.cpu.load1, 2) }} /
                      {{ formatNumber(overview.latest_metrics.cpu.load5, 2) }} /
                      {{ formatNumber(overview.latest_metrics.cpu.load15, 2) }}
                    </span>
                  </div>
                </div>
              </section>

              <section class="panel metric-card">
                <header class="panel-header">
                  <h3>内存</h3>
                  <span class="panel-caption">{{ formatDateTime(overview.latest_metrics.memory?.collected_at) }}</span>
                </header>
                <el-empty v-if="!overview.latest_metrics.memory" description="暂无内存快照" :image-size="60" />
                <div v-else class="kv-grid">
                  <div class="kv-item">
                    <span class="info-label">内存总量</span>
                    <span class="info-value">{{ formatKb(overview.latest_metrics.memory.mem_total_kb) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">可用内存</span>
                    <span class="info-value">{{ formatKb(overview.latest_metrics.memory.mem_available_kb) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">使用率</span>
                    <span class="info-value" :class="usageTone(overview.latest_metrics.memory.used_pct)">
                      {{ formatPercent(overview.latest_metrics.memory.used_pct) }}
                    </span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">Swap 使用率</span>
                    <span class="info-value">{{ formatPercent(overview.latest_metrics.memory.swap_used_pct) }}</span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">OOM 次数</span>
                    <span class="info-value" :class="overview.latest_metrics.memory.oom_kill_count > 0 ? 'error-text' : ''">
                      {{ formatNumber(overview.latest_metrics.memory.oom_kill_count) }}
                    </span>
                  </div>
                  <div class="kv-item">
                    <span class="info-label">脏页</span>
                    <span class="info-value">{{ formatKb(overview.latest_metrics.memory.dirty_kb) }}</span>
                  </div>
                </div>
              </section>
            </div>

            <section class="panel table-panel">
              <header class="panel-header">
                <h3>文件系统</h3>
              </header>
              <el-table :data="overview.latest_metrics.filesystems" border stripe>
                <template #empty><el-empty description="暂无文件系统快照" :image-size="60" /></template>
                <el-table-column prop="mount_point" label="挂载点" min-width="140" show-overflow-tooltip />
                <el-table-column prop="device" label="设备" min-width="150" show-overflow-tooltip />
                <el-table-column label="总量" width="110" align="right">
                  <template #default="{ row }">{{ formatKb(row.total_kb) }}</template>
                </el-table-column>
                <el-table-column label="已用" width="110" align="right">
                  <template #default="{ row }">{{ formatKb(row.used_kb) }}</template>
                </el-table-column>
                <el-table-column label="使用率" width="170">
                  <template #default="{ row }">
                    <div class="usage-cell">
                      <el-progress
                        :percentage="percentValue(row.used_pct)"
                        :stroke-width="6"
                        :show-text="false"
                        :color="usageColor(row.used_pct)"
                      />
                      <span class="usage-text">{{ formatPercent(row.used_pct) }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="只读" width="70" align="center">
                  <template #default="{ row }">
                    <el-tag v-if="row.is_readonly" type="warning" size="small">是</el-tag>
                    <span v-else>否</span>
                  </template>
                </el-table-column>
              </el-table>
            </section>

            <section class="panel table-panel">
              <header class="panel-header">
                <h3>磁盘 IO</h3>
              </header>
              <el-table :data="overview.latest_metrics.disk_io" border stripe>
                <template #empty><el-empty description="暂无磁盘IO快照" :image-size="60" /></template>
                <el-table-column prop="device" label="设备" min-width="120" />
                <el-table-column label="IO 繁忙度" width="120" align="right">
                  <template #default="{ row }">{{ formatPercent(row.util_pct) }}</template>
                </el-table-column>
                <el-table-column label="等待 ms" width="110" align="right">
                  <template #default="{ row }">{{ formatNumber(row.await_ms, 2) }}</template>
                </el-table-column>
                <el-table-column label="IOPS 读/写" width="150" align="right">
                  <template #default="{ row }">{{ formatNumber(row.read_iops, 1) }} / {{ formatNumber(row.write_iops, 1) }}</template>
                </el-table-column>
                <el-table-column label="吞吐 读/写 KiB/s" width="190" align="right">
                  <template #default="{ row }">{{ formatNumber(row.read_kbps, 1) }} / {{ formatNumber(row.write_kbps, 1) }}</template>
                </el-table-column>
              </el-table>
            </section>

            <section class="panel table-panel">
              <header class="panel-header">
                <h3>网络接口</h3>
              </header>
              <el-table :data="overview.latest_metrics.network" border stripe>
                <template #empty><el-empty description="暂无网络接口快照" :image-size="60" /></template>
                <el-table-column prop="iface" label="网卡" min-width="120" />
                <el-table-column label="链路状态" width="110">
                  <template #default="{ row }">
                    <el-tag :type="row.link_state === 'up' ? 'success' : row.link_state === 'down' ? 'danger' : 'info'" effect="light" size="small">
                      {{ linkStateLabel(row.link_state) }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="接收 KiB/s" width="130" align="right">
                  <template #default="{ row }">{{ formatNumber(row.rx_kbps, 2) }}</template>
                </el-table-column>
                <el-table-column label="发送 KiB/s" width="130" align="right">
                  <template #default="{ row }">{{ formatNumber(row.tx_kbps, 2) }}</template>
                </el-table-column>
                <el-table-column label="错误 收/发" width="120" align="right">
                  <template #default="{ row }">
                    <span :class="row.rx_errors > 0 || row.tx_errors > 0 ? 'error-text' : ''">{{ formatNumber(row.rx_errors) }} / {{ formatNumber(row.tx_errors) }}</span>
                  </template>
                </el-table-column>
              </el-table>
            </section>
          </template>
        </section>

        <section class="panel">
          <header class="panel-header">
            <h3>最近采集批次</h3>
            <el-tag
              v-if="overview.latest_run"
              :color="COLLECT_STATUS_COLORS[overview.latest_run.status] || '#86909c'"
              effect="dark"
              class="solid-tag"
            >
              {{ COLLECT_STATUS_LABELS[overview.latest_run.status] || overview.latest_run.status }}
            </el-tag>
          </header>
          <el-empty v-if="!overview.latest_run" description="暂无采集记录" :image-size="60" />
          <div v-else class="info-grid">
            <div class="info-item info-wide">
              <span class="info-label">批次 UUID</span>
              <span class="info-value mono">{{ overview.latest_run.run_uuid }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">触发方式</span>
              <span class="info-value">{{ triggerLabel(overview.latest_run.trigger_type) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">状态</span>
              <span class="info-value">{{ COLLECT_STATUS_LABELS[overview.latest_run.status] || overview.latest_run.status }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">开始时间</span>
              <span class="info-value">{{ formatDateTime(overview.latest_run.started_at) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">结束时间</span>
              <span class="info-value">{{ formatDateTime(overview.latest_run.finished_at) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">错误码</span>
              <span class="info-value">{{ overview.latest_run.error_code || '—' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">采集项总数</span>
              <span class="info-value">{{ formatNumber(overview.latest_run.items_total) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">成功项数</span>
              <span class="info-value success-text">{{ formatNumber(overview.latest_run.items_success) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">失败项数</span>
              <span class="info-value" :class="overview.latest_run.items_failed > 0 ? 'error-text' : 'success-text'">
                {{ formatNumber(overview.latest_run.items_failed) }}
              </span>
            </div>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, watch } from 'vue'
import { getNodeOverview } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import {
  formatDateTime,
  formatNumber,
  formatPercent,
  formatKb,
  NODE_STATUS_COLORS,
  NODE_STATUS_LABELS,
  COLLECT_STATUS_COLORS,
  COLLECT_STATUS_LABELS,
  RAID_HEALTH_COLORS,
  RAID_HEALTH_LABELS,
  SEVERITY_COLORS,
  SEVERITY_LABELS,
} from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const { data: overview, loading, error, load, reset } = useAsyncResource(getNodeOverview)

const KERNEL_CATEGORY_LABELS = {
  MCE: '机器检查(MCE)',
  EDAC: '内存纠错(EDAC)',
  OOM: '内存溢出(OOM)',
  EXT4: 'EXT4 文件系统',
  IO_ERROR: '磁盘 IO 错误',
  SCSI: 'SCSI/磁盘',
  RAID: 'RAID',
  NIC: '网卡',
  PCI: 'PCIe',
  USB: 'USB',
  THERMAL: '温度',
  MEMORY: '内存',
  CPU: 'CPU',
  OTHER: '其他',
  memory: '内存',
  cpu: 'CPU',
  disk: '磁盘',
  storage: '存储',
  network: '网络',
  nic: '网卡',
  pci: 'PCI',
  usb: 'USB',
  thermal: '温度',
  power: '电源',
  hardware: '硬件',
  io: 'IO',
  filesystem: '文件系统',
  raid: 'RAID',
  other: '其他',
}

const TRIGGER_LABELS = { schedule: '定时采集', manual: '手动采集' }
const LINK_STATE_LABELS = { up: '已连接', down: '未连接', unknown: '未知' }

function isBlankKey(value) {
  return value === null || value === undefined || value === '' || value === 'None' || value === 'null'
}

function severityLabel(severity) {
  if (isBlankKey(severity)) return '未分级'
  return SEVERITY_LABELS[severity] || severity
}

function kernelCategoryLabel(category) {
  if (isBlankKey(category)) return '未分类'
  const key = String(category)
  return KERNEL_CATEGORY_LABELS[key] || KERNEL_CATEGORY_LABELS[key.toLowerCase()] || key
}

function triggerLabel(value) {
  return TRIGGER_LABELS[value] || value || '—'
}

function linkStateLabel(value) {
  return LINK_STATE_LABELS[value] || value || '—'
}

function splitTags(value) {
  return String(value)
    .split(/[,，]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

const stats = (values) =>
  Object.entries(values || {}).map(([severity, count]) => ({
    severity,
    count,
    color: SEVERITY_COLORS[severity] || '#86909c',
    label: severityLabel(severity),
  }))

const riskSeverityStats = computed(() => stats(overview.value?.risks.risks_by_severity))
const kernelSeverityStats = computed(() => stats(overview.value?.kernel_events.by_severity))
const kernelCategoryStats = computed(() =>
  Object.entries(overview.value?.kernel_events.by_category || {}).map(([category, count]) => ({
    category,
    label: kernelCategoryLabel(category),
    count,
  })),
)

function toPercentNumber(value) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? Math.min(100, Math.max(0, parsed)) : 0
}

function percentValue(value) {
  return toPercentNumber(value)
}

function usageColor(value) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '#86909c'
  if (parsed >= 85) return '#f53f3f'
  if (parsed >= 70) return '#ff7d00'
  return '#00b42a'
}

function usageTone(value) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return ''
  if (parsed >= 85) return 'error-text'
  if (parsed >= 70) return 'warning-text'
  return ''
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
.overview-tab {
  min-height: 320px;
}

.tab-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.toolbar-caption {
  color: #86909c;
  font-size: 13px;
}

.tab-alert,
.source-alert {
  margin-bottom: 16px;
}

.tab-body {
  min-height: 240px;
}

.overview-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
  padding: 18px 20px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: linear-gradient(135deg, #f7faff 0%, #ffffff 60%);
}

.hero-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.hero-hostname {
  color: #1d2129;
  font-size: 18px;
  font-weight: 600;
}

.hero-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 20px;
  margin-top: 10px;
  color: #4e5969;
  font-size: 13px;
}

.meta-label {
  margin-right: 6px;
  color: #86909c;
}

.hero-side {
  flex: 0 0 auto;
  padding-left: 20px;
  border-left: 1px solid #e5e6eb;
  text-align: right;
}

.hero-side-label {
  color: #86909c;
  font-size: 12px;
}

.hero-side-value {
  margin-top: 4px;
  color: #1d2129;
  font-size: 14px;
  font-weight: 500;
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

.panel-caption {
  color: #86909c;
  font-size: 12px;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px 20px;
}

.info-item,
.kv-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.info-wide {
  grid-column: span 2;
}

.info-label {
  color: #86909c;
  font-size: 12px;
}

.info-value,
.kv-item .info-value {
  color: #1d2129;
  font-size: 14px;
  line-height: 20px;
  word-break: break-word;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  color: #4e5969;
}

.tag-item {
  margin: 0 6px 4px 0;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.summary-card {
  margin-bottom: 16px;
}

.summary-main {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 12px;
}

.summary-number {
  color: #1d2129;
  font-size: 28px;
  font-weight: 600;
  line-height: 1.1;
}

.summary-unit {
  color: #86909c;
  font-size: 12px;
}

.chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.stat-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-radius: 6px;
  background: #f7f8fa;
}

.stat-warning {
  grid-column: span 2;
}

.stat-label {
  color: #4e5969;
  font-size: 12px;
}

.stat-value {
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.raid-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px 20px;
}

.raid-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.section-block {
  margin-bottom: 16px;
}

.section-title h3 {
  margin: 0 0 12px;
  color: #1d2129;
  font-size: 15px;
  font-weight: 600;
}

.metric-summary-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.kv-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px 16px;
}

.kv-wide {
  grid-column: span 2;
}

.table-panel {
  overflow: hidden;
}

.usage-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.usage-cell :deep(.el-progress) {
  flex: 1;
  min-width: 60px;
}

.usage-text {
  flex: 0 0 auto;
  color: #4e5969;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.solid-tag {
  border: none;
  color: #fff;
}

.plain-tag {
  border-color: transparent;
}

.success-text {
  color: #00b42a;
}

.warning-text {
  color: #ff7d00;
}

.error-text {
  color: #f53f3f;
}

@media (max-width: 1200px) {
  .summary-grid {
    grid-template-columns: 1fr;
  }

  .info-grid,
  .raid-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric-summary-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 720px) {
  .overview-hero {
    align-items: flex-start;
    flex-direction: column;
  }

  .hero-side {
    padding-left: 0;
    border-left: none;
    text-align: left;
  }

  .info-grid,
  .raid-grid,
  .kv-grid {
    grid-template-columns: 1fr;
  }

  .info-wide,
  .kv-wide {
    grid-column: auto;
  }
}
</style>
