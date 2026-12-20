<template>
  <section v-loading="loading" class="metrics-tab">
    <div class="filter-bar">
      <div class="quick-ranges">
        <span class="range-title">时间范围</span>
        <el-radio-group v-model="quickRange" size="small" @change="onQuickChange">
          <el-radio-button v-for="option in QUICK_RANGES" :key="option.minutes" :value="option.minutes">
            {{ option.label }}
          </el-radio-button>
        </el-radio-group>
        <el-date-picker
          v-model="range"
          type="datetimerange"
          size="small"
          range-separator="至"
          start-placeholder="自定义开始时间"
          end-placeholder="自定义结束时间"
          @change="onRangeChange"
        />
        <el-tag type="success" effect="plain" size="small">对象快照模式</el-tag>
      </div>
      <div class="toolbar-right">
        <span class="live-badge" :class="{ on: autoRefresh }"><i class="live-dot" />{{ autoRefresh ? '实时刷新 30 秒' : '已暂停刷新' }}</span>
        <el-switch v-model="autoRefresh" size="small" />
        <span v-if="lastUpdatedAt" class="last-updated">更新于 {{ lastUpdatedText }}</span>
        <el-button type="primary" size="small" :loading="loading" @click="refresh()">查询与刷新</el-button>
      </div>
    </div>

    <el-alert v-if="error || validationError" :title="error || validationError" type="error" show-icon :closable="false" class="tab-alert" />

    <div v-if="data && !hasAnyData && !loading && !error" class="empty-panel">
      <el-empty description="暂无指标数据" :image-size="70" />
    </div>

    <template v-if="data && hasAnyData">
      <div class="snapshot-panel">
        <div class="snapshot-header">
          <span class="snapshot-title">最新运行状态</span>
          <span class="snapshot-time">最近采样：{{ formatDateTime(latestAt) }}</span>
          <span class="snapshot-range">趋势区间：{{ formatDateTime(data.start_time) }} 至 {{ formatDateTime(data.end_time) }}</span>
        </div>
        <div class="overview-grid">
          <div v-for="card in overviewCards" :key="card.key" class="overview-card">
            <span class="overview-label">{{ card.label }}</span>
            <span class="overview-value" :class="card.tone">{{ card.value }}</span>
            <span class="overview-sub">{{ card.sub }}</span>
          </div>
        </div>
      </div>

      <el-tabs v-model="activeGroup" class="metric-tabs">
        <el-tab-pane label="CPU" name="cpu">
          <div class="charts-grid single">
            <MetricChart
              title="CPU 使用率趋势"
              subtitle="按时间范围历史采样生成"
              unit="%"
              :series="cpuTrend"
              :min-y="0"
              :max-y="100"
            />
          </div>
          <div class="snapshot-table-head">
            <span class="snapshot-table-title">当前对象快照</span>
            <span class="snapshot-table-hint">同一对象只展示一行最新值，采集后更新显示，不再堆积重复历史行</span>
          </div>
          <el-table :data="cpuRows" border stripe max-height="360">
            <template #empty>
              <el-empty v-if="!loading && !error" description="暂无 CPU 指标" :image-size="60" />
              <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
            </template>
            <el-table-column label="对象" width="110" fixed="left">
              <template #default>整机 CPU</template>
            </el-table-column>
            <el-table-column label="使用率" min-width="190">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(cpuUsage(row))" :stroke-width="8" :show-text="false" :color="meterColor(cpuUsage(row), 70, 85)" />
                  <span class="meter-text" :class="valueClass(cpuUsage(row), 70, 85)">{{ formatPercent(cpuUsage(row)) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="用户态" min-width="150">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.user_pct)" :stroke-width="6" :show-text="false" color="#165dff" />
                  <span class="meter-text">{{ formatPercent(row.user_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="系统态" min-width="150">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.sys_pct)" :stroke-width="6" :show-text="false" color="#7b61ff" />
                  <span class="meter-text">{{ formatPercent(row.sys_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="IO 等待" min-width="150">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.iowait_pct)" :stroke-width="6" :show-text="false" :color="meterColor(row.iowait_pct, 15, 30)" />
                  <span class="meter-text" :class="valueClass(row.iowait_pct, 15, 30)">{{ formatPercent(row.iowait_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="负载 1/5/15" width="175" align="right">
              <template #default="{ row }">
                <span :class="valueClass(row.load1, 6, 12)">{{ formatNumber(row.load1, 2) }}</span>
                <span class="muted-sep">/</span>{{ formatNumber(row.load5, 2) }}<span class="muted-sep">/</span>{{ formatNumber(row.load15, 2) }}
              </template>
            </el-table-column>
            <el-table-column label="进程 运行/阻塞" width="140" align="right">
              <template #default="{ row }">
                {{ row.procs_running ?? '—' }}<span class="muted-sep">/</span><span :class="valueClass(row.procs_blocked, 1, 5)">{{ row.procs_blocked ?? '—' }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="内存" name="memory">
          <div class="charts-grid single">
            <MetricChart
              title="内存使用率趋势"
              subtitle="按时间范围历史采样生成"
              unit="%"
              :series="memoryTrend"
              :min-y="0"
              :max-y="100"
            />
          </div>
          <div class="snapshot-table-head">
            <span class="snapshot-table-title">当前对象快照</span>
            <span class="snapshot-table-hint">同一对象只展示一行最新值，采集后更新显示</span>
          </div>
          <el-table :data="memoryRows" border stripe>
            <template #empty>
              <el-empty v-if="!loading && !error" description="暂无内存指标" :image-size="60" />
              <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
            </template>
            <el-table-column label="对象" width="110" fixed="left">
              <template #default>物理内存</template>
            </el-table-column>
            <el-table-column label="使用率" min-width="220">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.used_pct)" :stroke-width="10" :show-text="false" :color="meterColor(row.used_pct, 75, 85)" />
                  <span class="meter-text" :class="valueClass(row.used_pct, 75, 85)">{{ formatPercent(row.used_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="总内存" min-width="120" align="right">
              <template #default="{ row }">{{ formatKb(row.mem_total_kb) }}</template>
            </el-table-column>
            <el-table-column label="可用内存" min-width="120" align="right">
              <template #default="{ row }">{{ formatKb(row.mem_available_kb) }}</template>
            </el-table-column>
            <el-table-column label="Swap 使用率" min-width="160">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.swap_used_pct)" :stroke-width="6" :show-text="false" :color="meterColor(row.swap_used_pct, 50, 80)" />
                  <span class="meter-text" :class="valueClass(row.swap_used_pct, 50, 80)">{{ formatPercent(row.swap_used_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="OOM 次数" width="110" align="right">
              <template #default="{ row }"><span :class="valueClass(row.oom_kill_count, 1, 1)">{{ row.oom_kill_count ?? '—' }}</span></template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="文件系统" name="filesystems">
          <div class="charts-grid single">
            <MetricChart
              title="最高文件系统使用率趋势"
              subtitle="每个采样点取所有挂载点的最高使用率"
              unit="%"
              :series="filesystemTrend"
              :min-y="0"
              :max-y="100"
            />
          </div>
          <div class="snapshot-table-head">
            <span class="snapshot-table-title">当前对象快照</span>
            <span class="snapshot-table-hint">每个挂载点只展示一行最新值，采集后更新显示</span>
          </div>
          <el-table :data="filesystemRows" border stripe max-height="420">
            <template #empty>
              <el-empty v-if="!loading && !error" description="暂无文件系统指标" :image-size="60" />
              <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
            </template>
            <el-table-column label="挂载点" min-width="130" fixed="left" show-overflow-tooltip>
              <template #default="{ row }"><b class="object-name">{{ row.mount_point || '—' }}</b></template>
            </el-table-column>
            <el-table-column label="设备" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.device || '—' }}</template>
            </el-table-column>
            <el-table-column label="使用率" min-width="200">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.used_pct)" :stroke-width="9" :show-text="false" :color="meterColor(row.used_pct, 75, 85)" />
                  <span class="meter-text" :class="valueClass(row.used_pct, 75, 85)">{{ formatPercent(row.used_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="已用" min-width="110" align="right">
              <template #default="{ row }">{{ formatKb(row.used_kb) }}</template>
            </el-table-column>
            <el-table-column label="可用" min-width="110" align="right">
              <template #default="{ row }">{{ formatKb(row.avail_kb) }}</template>
            </el-table-column>
            <el-table-column label="总容量" min-width="110" align="right">
              <template #default="{ row }">{{ formatKb(row.total_kb) }}</template>
            </el-table-column>
            <el-table-column label="挂载状态" width="100">
              <template #default="{ row }">
                <el-tag v-if="row.is_readonly === true" type="danger" size="small">只读</el-tag>
                <el-tag v-else-if="row.is_readonly === false" type="success" size="small">可读写</el-tag>
                <span v-else class="muted-text">—</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="磁盘 IO" name="disk_io">
          <div class="charts-grid">
            <MetricChart
              title="磁盘最高 IO 繁忙度趋势"
              subtitle="每个采样点取所有磁盘的最高 IO 繁忙度，取自 iostat %util"
              unit="%"
              :series="diskUtilTrend"
              :min-y="0"
              :max-y="100"
            />
            <MetricChart
              title="磁盘最高等待趋势"
              subtitle="每个采样点取所有磁盘的最大平均等待"
              unit=" ms"
              :series="diskAwaitTrend"
              :min-y="0"
              :area="false"
            />
          </div>
          <div class="snapshot-table-head">
            <span class="snapshot-table-title">当前对象快照</span>
            <span class="snapshot-table-hint">每块磁盘只展示一行最新值；IO 繁忙度取自 iostat %util，表示设备处理 IO 的时间占比，不是容量使用率</span>
          </div>
          <el-table :data="diskRows" border stripe max-height="420">
            <template #empty>
              <el-empty v-if="!loading && !error" description="暂无磁盘 IO 指标" :image-size="60" />
              <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
            </template>
            <el-table-column label="设备" width="110" fixed="left">
              <template #default="{ row }"><b class="object-name">{{ row.device || '—' }}</b></template>
            </el-table-column>
            <el-table-column label="IO 繁忙度" min-width="200">
              <template #default="{ row }">
                <div class="meter-cell">
                  <el-progress :percentage="percentValue(row.util_pct)" :stroke-width="9" :show-text="false" :color="meterColor(row.util_pct, 70, 85)" />
                  <span class="meter-text" :class="valueClass(row.util_pct, 70, 85)">{{ formatPercent(row.util_pct) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="平均等待" width="120" align="right">
              <template #default="{ row }">
                <span :class="valueClass(row.await_ms, 50, 100)">{{ row.await_ms === null || row.await_ms === undefined ? '—' : `${formatNumber(row.await_ms, 2)} ms` }}</span>
              </template>
            </el-table-column>
            <el-table-column label="IOPS 读/写" min-width="150" align="right">
              <template #default="{ row }">
                {{ formatNumber(row.read_iops, 1) }}<span class="muted-sep">/</span>{{ formatNumber(row.write_iops, 1) }}
              </template>
            </el-table-column>
            <el-table-column label="吞吐 读/写" min-width="250" align="right">
              <template #default="{ row }">
                {{ formatKbps(row.read_kbps) }}<span class="muted-sep">/</span>{{ formatKbps(row.write_kbps) }}
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="网络" name="network">
          <div class="charts-grid single">
            <MetricChart
              title="网络吞吐趋势"
              subtitle="基于当前展示接口汇总接收与发送速率"
              unit=" KiB/s"
              :series="networkTrend"
              :area="false"
            />
          </div>
          <div class="network-toolbar">
            <el-switch v-model="hideVirtual" size="small" active-text="隐藏虚拟接口" />
            <span class="network-hint">
              最新快照接口 {{ networkTotal }} 个，当前展示 {{ networkRows.length }} 个；虚拟接口包含 br、veth、docker、virbr 等
            </span>
          </div>
          <div class="snapshot-table-head">
            <span class="snapshot-table-title">当前对象快照</span>
            <span class="snapshot-table-hint">每个网卡接口只展示一行最新值，采集后更新显示</span>
          </div>
          <el-table :data="networkRows" border stripe max-height="420">
            <template #empty>
              <el-empty v-if="!loading && !error" description="当前筛选条件下暂无网卡接口" :image-size="60" />
              <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
            </template>
            <el-table-column label="接口" width="130" fixed="left">
              <template #default="{ row }"><b class="object-name">{{ row.iface || '—' }}</b></template>
            </el-table-column>
            <el-table-column label="链路状态" width="110">
              <template #default="{ row }">
                <el-tag :type="linkStateType(row.link_state)" size="small" effect="light">{{ linkStateLabel(row.link_state) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="networkHasSpeed" label="速率 Mbps" width="110" align="right">
              <template #default="{ row }">{{ row.speed_mbps ?? '—' }}</template>
            </el-table-column>
            <el-table-column label="接收速率" min-width="150" align="right">
              <template #default="{ row }">{{ formatKbps(row.rx_kbps) }}</template>
            </el-table-column>
            <el-table-column label="发送速率" min-width="150" align="right">
              <template #default="{ row }">{{ formatKbps(row.tx_kbps) }}</template>
            </el-table-column>
            <el-table-column label="错误 收/发" width="120" align="right">
              <template #default="{ row }">
                <span :class="valueClass((Number(row.rx_errors) || 0) + (Number(row.tx_errors) || 0), 1, 100)">{{ row.rx_errors ?? 0 }}<span class="muted-sep">/</span>{{ row.tx_errors ?? 0 }}</span>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </template>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { getNodeMetrics } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import { formatDateTime, formatKb, formatNumber, formatPercent } from '../../utils/format.js'
import MetricChart from './MetricChart.vue'

const props = defineProps({ nodeId: { type: Number, required: true } })
const range = ref(null)
const quickRange = ref(60)
const activeGroup = ref('cpu')
const hideVirtual = ref(true)
const validationError = ref('')
const autoRefresh = ref(true)
const lastUpdatedAt = ref(null)
let refreshTimer = null
const { data, loading, error, load, refreshSilently, reset } = useAsyncResource(getNodeMetrics)

const QUICK_RANGES = [
  { label: '15 分钟', minutes: 15 },
  { label: '1 小时', minutes: 60 },
  { label: '6 小时', minutes: 360 },
  { label: '24 小时', minutes: 1440 },
  { label: '7 天', minutes: 10080 },
]

const LINK_STATE_LABELS = { up: '已连接', down: '未连接', unknown: '未知' }
const VIRTUAL_PREFIXES = 'lo veth docker br virbr tap tun cali flannel cni kube dummy vxlan virsh vlan vnet'.split(' ')
const PHYSICAL_PREFIXES = 'eth enp ens eno em bond team ib wl'.split(' ')

function linkStateLabel(value) {
  if (value === null || value === undefined || value === '') return '—'
  return LINK_STATE_LABELS[value] || value
}

function linkStateType(value) {
  if (value === 'up') return 'success'
  if (value === 'down') return 'danger'
  return 'info'
}

function toNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function cpuUsage(row) {
  if (!row) return null
  const idle = toNumber(row.idle_pct)
  if (idle !== null) return Math.max(0, 100 - idle)
  const user = toNumber(row.user_pct)
  if (user === null) return null
  return user + (toNumber(row.sys_pct) || 0)
}

function percentValue(value) {
  const num = toNumber(value)
  if (num === null) return 0
  return Math.min(100, Math.max(0, num))
}

function meterColor(value, warn, danger) {
  const num = toNumber(value)
  if (num === null) return '#c9cdd4'
  if (num >= danger) return '#f53f3f'
  if (num >= warn) return '#ff7d00'
  return '#00b42a'
}

function valueClass(value, warn, danger) {
  const num = toNumber(value)
  if (num === null) return ''
  if (num >= danger) return 'danger-text'
  if (num >= warn) return 'warning-text'
  return ''
}

function formatKbps(value) {
  const num = toNumber(value)
  if (num === null) return '—'
  if (Math.abs(num) >= 1024) return `${(num / 1024).toFixed(2)} MiB/s`
  return `${num.toFixed(2)} KiB/s`
}

function latestModelRows(rows) {
  const list = rows || []
  if (!list.length) return []
  const latestTime = list.reduce((max, row) => (row.collected_at > max ? row.collected_at : max), list[0].collected_at)
  return list.filter((row) => row.collected_at === latestTime)
}

const currentSnapshot = computed(() => {
  const current = data.value?.current
  if (current) {
    return {
      cpu: current.cpu || null,
      memory: current.memory || null,
      filesystems: current.filesystems || [],
      disk_io: current.disk_io || [],
      network: current.network || [],
    }
  }
  return {
    cpu: latestModelRows(data.value?.cpu || []).at(-1) || null,
    memory: latestModelRows(data.value?.memory || []).at(-1) || null,
    filesystems: latestModelRows(data.value?.filesystems || []),
    disk_io: latestModelRows(data.value?.disk_io || []),
    network: latestModelRows(data.value?.network || []),
  }
})

const hasAnyData = computed(() => {
  const snap = currentSnapshot.value
  const buckets = [data.value?.cpu, data.value?.memory, data.value?.filesystems, data.value?.disk_io, data.value?.network]
  return Boolean(snap.cpu || snap.memory || snap.filesystems.length || snap.disk_io.length || snap.network.length || buckets.some((rows) => (rows || []).length))
})

const cpuRows = computed(() => (currentSnapshot.value.cpu ? [currentSnapshot.value.cpu] : []))
const memoryRows = computed(() => (currentSnapshot.value.memory ? [currentSnapshot.value.memory] : []))
const filesystemRows = computed(() => currentSnapshot.value.filesystems)
const diskRows = computed(() => currentSnapshot.value.disk_io)
const networkTotal = computed(() => currentSnapshot.value.network.length)

const networkHasSpeed = computed(() => networkRows.value.some((row) => row.speed_mbps !== null && row.speed_mbps !== undefined))

function isVirtualIface(name) {
  const value = String(name || '').toLowerCase()
  return VIRTUAL_PREFIXES.some((prefix) => value.startsWith(prefix))
}

function isVisibleIface(row) {
  const name = String(row.iface || '').toLowerCase()
  const state = String(row.link_state || '').toLowerCase()
  if (isVirtualIface(name)) {
    return state === 'up' && (Number(row.rx_kbps || 0) > 0 || Number(row.tx_kbps || 0) > 0)
  }
  if (state === 'up') return true
  if (PHYSICAL_PREFIXES.some((prefix) => name.startsWith(prefix))) return true
  return Number(row.rx_kbps || 0) > 0 || Number(row.tx_kbps || 0) > 0 || Number(row.rx_errors || 0) > 0
}

const networkRows = computed(() => {
  const rows = currentSnapshot.value.network
  if (!hideVirtual.value) return rows
  return rows.filter(isVisibleIface)
})

const latestAt = computed(() => {
  const snap = currentSnapshot.value
  const moments = []
  if (snap.cpu?.collected_at) moments.push(snap.cpu.collected_at)
  if (snap.memory?.collected_at) moments.push(snap.memory.collected_at)
  for (const row of [...snap.filesystems, ...snap.disk_io, ...snap.network]) {
    if (row.collected_at) moments.push(row.collected_at)
  }
  if (!moments.length) return null
  return moments.reduce((max, value) => (value > max ? value : max), moments[0])
})

const overviewCards = computed(() => {
  const snap = currentSnapshot.value
  const cpu = snap.cpu
  const memory = snap.memory
  const maxFs = snap.filesystems.reduce((best, row) => {
    const value = toNumber(row.used_pct)
    return value !== null && (!best || value > best.value) ? { value, mount: row.mount_point } : best
  }, null)
  const maxDiskUtil = snap.disk_io.reduce((best, row) => {
    const value = toNumber(row.util_pct)
    return value !== null && (best === null || value > best) ? value : best
  }, null)
  const maxAwait = snap.disk_io.reduce((best, row) => {
    const value = toNumber(row.await_ms)
    return value !== null && (best === null || value > best) ? value : best
  }, null)
  const activeNets = snap.network.filter((row) => String(row.link_state || '').toLowerCase() === 'up')
  const rxTotal = activeNets.reduce((sum, row) => sum + (toNumber(row.rx_kbps) || 0), 0)
  const txTotal = activeNets.reduce((sum, row) => sum + (toNumber(row.tx_kbps) || 0), 0)
  const usage = cpuUsage(cpu)
  return [
    {
      key: 'cpu',
      label: 'CPU 使用率',
      value: formatPercent(usage),
      tone: valueClass(usage, 70, 85),
      sub: cpu ? `用户态 ${formatPercent(cpu.user_pct)} / 系统态 ${formatPercent(cpu.sys_pct)} / IO 等待 ${formatPercent(cpu.iowait_pct)}` : '暂无 CPU 采样',
    },
    {
      key: 'load',
      label: '1 分钟负载',
      value: cpu ? formatNumber(cpu.load1, 2) : '—',
      tone: '',
      sub: cpu ? `5 分钟 ${formatNumber(cpu.load5, 2)} / 15 分钟 ${formatNumber(cpu.load15, 2)}` : '暂无负载采样',
    },
    {
      key: 'memory',
      label: '内存使用率',
      value: memory ? formatPercent(memory.used_pct) : '—',
      tone: valueClass(memory?.used_pct, 75, 85),
      sub: memory ? `可用 ${formatKb(memory.mem_available_kb)} / 总量 ${formatKb(memory.mem_total_kb)}` : '暂无内存采样',
    },
    {
      key: 'fs',
      label: '最高文件系统使用率',
      value: maxFs ? formatPercent(maxFs.value) : '—',
      tone: valueClass(maxFs?.value, 75, 85),
      sub: maxFs ? `挂载点 ${maxFs.mount}` : '暂无文件系统采样',
    },
    {
      key: 'disk',
      label: '最高磁盘 IO 繁忙度',
      value: maxDiskUtil === null ? '—' : formatPercent(maxDiskUtil),
      tone: valueClass(maxDiskUtil, 70, 85),
      sub: maxAwait === null ? '暂无磁盘 IO 采样' : `最大等待 ${formatNumber(maxAwait, 2)} ms`,
    },
    {
      key: 'network',
      label: '活动网卡',
      value: `${activeNets.length} / ${snap.network.length}`,
      tone: '',
      sub: `接收 ${formatNumber(rxTotal, 2)} KiB/s / 发送 ${formatNumber(txTotal, 2)} KiB/s`,
    },
  ]
})

function sortedRows(rows) {
  return [...(rows || [])].sort((a, b) => (a.collected_at < b.collected_at ? -1 : a.collected_at > b.collected_at ? 1 : 0))
}

function groupedMaxPoints(rows, valueGetter) {
  const map = new Map()
  for (const row of rows || []) {
    const value = toNumber(valueGetter(row))
    if (value === null || !row.collected_at) continue
    const prev = map.get(row.collected_at)
    if (prev === undefined || value > prev) map.set(row.collected_at, value)
  }
  return [...map.entries()]
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .map(([t, y]) => ({ t, y }))
}

const cpuTrend = computed(() => [
  {
    name: 'CPU 使用率',
    color: '#165dff',
    points: sortedRows(data.value?.cpu).map((row) => ({ t: row.collected_at, y: cpuUsage(row) })).filter((point) => point.y !== null),
  },
])

const memoryTrend = computed(() => [
  {
    name: '内存使用率',
    color: '#00b42a',
    points: sortedRows(data.value?.memory).map((row) => ({ t: row.collected_at, y: row.used_pct })),
  },
])

const filesystemTrend = computed(() => [
  {
    name: '最高使用率',
    color: '#ff7d00',
    points: groupedMaxPoints(data.value?.filesystems, (row) => row.used_pct),
  },
])

const diskUtilTrend = computed(() => [
  {
    name: '最高 IO 繁忙度',
    color: '#ff7d00',
    points: groupedMaxPoints(data.value?.disk_io, (row) => row.util_pct),
  },
])

const diskAwaitTrend = computed(() => [
  {
    name: '最大等待',
    color: '#f53f3f',
    points: groupedMaxPoints(data.value?.disk_io, (row) => row.await_ms),
  },
])

const networkTrend = computed(() => {
  const visibleNames = new Set(networkRows.value.map((row) => row.iface))
  const totals = new Map()
  for (const row of data.value?.network || []) {
    if (!visibleNames.has(row.iface) || !row.collected_at) continue
    const current = totals.get(row.collected_at) || { rx: 0, tx: 0 }
    current.rx += toNumber(row.rx_kbps) || 0
    current.tx += toNumber(row.tx_kbps) || 0
    totals.set(row.collected_at, current)
  }
  const entries = [...totals.entries()].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
  return [
    { name: '接收', color: '#165dff', points: entries.map(([t, value]) => ({ t, y: Number(value.rx.toFixed(2)) })) },
    { name: '发送', color: '#00b42a', points: entries.map(([t, value]) => ({ t, y: Number(value.tx.toFixed(2)) })) },
  ]
})

function onQuickChange() {
  range.value = null
  refresh()
}

function onRangeChange(value) {
  if (value && value.length === 2) quickRange.value = null
  refresh()
}

function buildParams() {
  const params = { limit: 2000 }
  if (range.value && range.value.length === 2) {
    Object.assign(params, { start: range.value[0].toISOString(), end: range.value[1].toISOString() })
  } else {
    const end = new Date()
    const start = new Date(end.getTime() - (quickRange.value || 60) * 60 * 1000)
    Object.assign(params, { start: start.toISOString(), end: end.toISOString() })
  }
  return params
}

async function refresh(silent = false) {
  validationError.value = ''
  if (range.value && range.value.length === 2 && range.value[0] >= range.value[1]) {
    validationError.value = '开始时间必须早于结束时间'
    return null
  }
  const params = buildParams()
  const result = silent
    ? await refreshSilently(props.nodeId, params)
    : await load(props.nodeId, params)
  if (result) lastUpdatedAt.value = new Date()
  return result
}

function stopTimer() {
  if (refreshTimer) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
}

function startTimer() {
  stopTimer()
  if (!autoRefresh.value) return
  refreshTimer = setInterval(() => {
    if (!document.hidden) refresh(true)
  }, 30000)
}

watch(autoRefresh, (enabled) => {
  if (enabled) startTimer()
  else stopTimer()
})

watch(
  () => props.nodeId,
  () => {
    reset()
    lastUpdatedAt.value = null
    refresh()
    startTimer()
  },
  { immediate: true },
)

onBeforeUnmount(stopTimer)

const lastUpdatedText = computed(() => {
  if (!lastUpdatedAt.value) return '—'
  const date = lastUpdatedAt.value
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
})
</script>

<style scoped>
.metrics-tab {
  min-height: 260px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.quick-ranges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.range-title {
  color: #4e5969;
  font-size: 13px;
}

.toolbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.live-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border-radius: 999px;
  background: #f2f3f5;
  color: #86909c;
  font-size: 12px;
  transition: all 0.2s ease;
}

.live-badge.on {
  background: #e8ffea;
  color: #009a29;
}

.live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.live-badge.on .live-dot {
  animation: live-breathe 1.6s ease-in-out infinite;
}

.last-updated {
  color: #86909c;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.muted-sep {
  margin: 0 3px;
  color: #c9cdd4;
}

.tab-alert {
  margin-bottom: 14px;
}

.empty-panel {
  padding: 28px 0;
}

.snapshot-panel {
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fff;
}

.snapshot-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.snapshot-title {
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.snapshot-time,
.snapshot-range {
  color: #86909c;
  font-size: 12px;
}

.overview-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
}

.overview-card {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 12px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
  min-width: 0;
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}

.overview-card:hover {
  transform: translateY(-2px);
  border-color: #bedaff;
  box-shadow: 0 6px 16px rgba(22, 93, 255, 0.08);
}

.overview-label {
  color: #86909c;
  font-size: 12px;
}

.overview-value {
  color: #1d2129;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.15;
}

.overview-sub {
  color: #86909c;
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.charts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.charts-grid.single {
  grid-template-columns: minmax(0, 1fr);
}

.snapshot-table-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
  margin: 4px 0 10px;
}

.snapshot-table-title {
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.snapshot-table-hint {
  color: #86909c;
  font-size: 12px;
}

.network-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.network-hint {
  color: #86909c;
  font-size: 12px;
}

.meter-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.meter-cell :deep(.el-progress) {
  flex: 1;
  min-width: 60px;
}

.meter-text {
  flex: none;
  min-width: 52px;
  color: #1d2129;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.object-name {
  color: #1d2129;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
}

.muted-text {
  color: #86909c;
}

.success-text {
  color: #00b42a;
}

.warning-text {
  color: #ff7d00;
  font-weight: 500;
}

.danger-text {
  color: #f53f3f;
  font-weight: 600;
}

.metric-tabs :deep(.el-tabs__header) {
  margin-bottom: 12px;
}

.metric-tabs :deep(.el-tab-pane) {
  animation: pane-in 0.28s ease both;
}

.metric-tabs :deep(.el-progress-bar__inner) {
  transition: width 0.45s ease, background-color 0.3s ease;
}

.metric-tabs :deep(.el-table__row) {
  transition: background-color 0.18s ease;
}

@keyframes pane-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes live-breathe {
  0%,
  100% {
    opacity: 1;
    box-shadow: 0 0 0 0 rgba(0, 180, 42, 0.45);
  }
  50% {
    opacity: 0.55;
    box-shadow: 0 0 0 4px rgba(0, 180, 42, 0);
  }
}

@media (max-width: 1200px) {
  .overview-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .charts-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 720px) {
  .overview-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
