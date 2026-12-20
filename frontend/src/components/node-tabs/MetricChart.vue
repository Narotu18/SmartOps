<template>
  <div class="metric-chart">
    <div class="chart-head">
      <div class="chart-title-wrap">
        <span class="chart-title">{{ title }}</span>
        <span v-if="subtitle" class="chart-subtitle">{{ subtitle }}</span>
      </div>
      <div class="chart-legend">
        <span v-for="item in normalizedSeries" :key="item.name" class="legend-item">
          <i class="legend-dot" :style="{ background: item.color, boxShadow: `0 0 0 3px ${item.color}22` }" />
          <span>{{ item.name }}</span>
          <b v-if="item.latest !== null" :style="{ color: item.color }">{{ formatValue(item.latest) }}</b>
        </span>
      </div>
    </div>
    <div class="chart-body" @mousemove="onMove" @mouseleave="onLeave">
      <div v-if="!hasData" class="chart-empty">暂无趋势数据</div>
      <template v-else>
        <svg ref="svgRef" class="chart-svg" :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" preserveAspectRatio="none" role="img" :aria-label="title">
          <defs>
            <linearGradient
              v-for="item in normalizedSeries"
              :id="`${gradientId}-${item.index}`"
              :key="`grad-${item.index}`"
              x1="0"
              y1="0"
              x2="0"
              y2="1"
            >
              <stop offset="0%" :stop-color="item.color" stop-opacity="0.28" />
              <stop offset="72%" :stop-color="item.color" stop-opacity="0.06" />
              <stop offset="100%" :stop-color="item.color" stop-opacity="0" />
            </linearGradient>
          </defs>
          <g class="grid-group">
            <line
              v-for="tick in yTicks"
              :key="`grid-${tick.label}`"
              :x1="PAD.left"
              :x2="WIDTH - PAD.right"
              :y1="tick.y"
              :y2="tick.y"
              class="grid-line"
            />
            <text
              v-for="tick in yTicks"
              :key="`y-${tick.label}`"
              :x="PAD.left - 8"
              :y="tick.y + 4"
              text-anchor="end"
              class="axis-label"
            >
              {{ tick.label }}
            </text>
          </g>
          <template v-for="item in normalizedSeries" :key="`shape-${item.index}-${item.signature}`">
            <path
              v-if="area && item.areaPath"
              :d="item.areaPath"
              :fill="`url(#${gradientId}-${item.index})`"
              class="area-shape"
            />
            <path
              :d="item.path"
              fill="none"
              :stroke="item.color"
              stroke-width="2.4"
              stroke-linejoin="round"
              stroke-linecap="round"
              pathLength="1"
              class="trend-line"
            />
          </template>
          <template v-if="hoverInfo">
            <line
              :x1="hoverInfo.x"
              :x2="hoverInfo.x"
              :y1="PAD.top"
              :y2="HEIGHT - PAD.bottom"
              class="crosshair"
            />
            <circle
              v-for="row in hoverInfo.rows"
              :key="`hover-dot-${row.name}`"
              :cx="hoverInfo.x"
              :cy="row.y"
              r="4.2"
              :fill="row.color"
              stroke="#fff"
              stroke-width="2"
            />
          </template>
          <template v-if="!hoverInfo">
            <template v-for="item in normalizedSeries" :key="`latest-${item.index}`">
              <circle
                v-if="item.latestPoint"
                :cx="item.latestPoint.x"
                :cy="item.latestPoint.y"
                r="6"
                :fill="item.color"
                opacity="0.22"
                class="pulse-ring"
              />
              <circle
                v-if="item.latestPoint"
                :cx="item.latestPoint.x"
                :cy="item.latestPoint.y"
                r="3.4"
                :fill="item.color"
                stroke="#fff"
                stroke-width="1.6"
              />
            </template>
          </template>
          <text
            v-for="(mark, index) in xTicks"
            :key="`x-${index}`"
            :x="mark.x"
            :y="HEIGHT - 5"
            :text-anchor="mark.anchor"
            class="axis-label"
          >
            {{ mark.label }}
          </text>
        </svg>
        <div v-if="hoverInfo" class="chart-tooltip" :style="tooltipStyle">
          <div class="tooltip-time">{{ hoverInfo.timeLabel }}</div>
          <div v-for="row in hoverInfo.rows" :key="`tip-${row.name}`" class="tooltip-row">
            <i class="tooltip-dot" :style="{ background: row.color }" />
            <span class="tooltip-name">{{ row.name }}</span>
            <b class="tooltip-value">{{ row.display }}</b>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  unit: { type: String, default: '' },
  series: { type: Array, default: () => [] },
  height: { type: Number, default: 188 },
  minY: { type: Number, default: null },
  maxY: { type: Number, default: null },
  area: { type: Boolean, default: true },
})

const WIDTH = 640
const HEIGHT = computed(() => props.height)
const PAD = { left: 50, right: 16, top: 16, bottom: 24 }
const MAX_POINTS = 180
const PALETTE = ['#165dff', '#00b42a', '#ff7d00', '#7b61ff', '#0fc6c2']
const gradientId = `metric-chart-${Math.random().toString(36).slice(2, 9)}`

const svgRef = ref(null)
const hoverTime = ref(null)

function toNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function toMs(value) {
  const time = new Date(value).getTime()
  return Number.isFinite(time) ? time : null
}

function downsample(points) {
  if (points.length <= MAX_POINTS) return points
  const step = (points.length - 1) / (MAX_POINTS - 1)
  const result = []
  for (let i = 0; i < MAX_POINTS; i += 1) {
    result.push(points[Math.round(i * step)])
  }
  return result
}

const rawSeries = computed(() => {
  return props.series.map((item, index) => {
    const points = (item.points || [])
      .map((point) => ({ t: toMs(point.t), y: toNumber(point.y) }))
      .filter((point) => point.t !== null && point.y !== null)
      .sort((a, b) => a.t - b.t)
    return {
      name: item.name || `序列 ${index + 1}`,
      color: item.color || PALETTE[index % PALETTE.length],
      rawPoints: downsample(points),
    }
  })
})

const hasData = computed(() => rawSeries.value.some((item) => item.rawPoints.length > 0))

const allTimes = computed(() => {
  const set = new Set()
  for (const item of rawSeries.value) {
    for (const point of item.rawPoints) set.add(point.t)
  }
  return [...set].sort((a, b) => a - b)
})

const timeRange = computed(() => {
  const stamps = allTimes.value
  if (!stamps.length) return { min: 0, max: 1 }
  const min = stamps[0]
  const max = stamps[stamps.length - 1]
  if (min === max) return { min: min - 1000, max: max + 1000 }
  return { min, max }
})

const valueRange = computed(() => {
  const values = rawSeries.value.flatMap((item) => item.rawPoints.map((point) => point.y))
  if (!values.length) return { min: 0, max: 1 }
  let min = props.minY !== null ? props.minY : Math.min(...values)
  let max = props.maxY !== null ? props.maxY : Math.max(...values)
  if (props.minY === null) {
    const padding = (max - min) * 0.14 || 1
    min -= padding
    if (min < 0 && Math.min(...values) >= 0) min = 0
  }
  if (props.maxY === null) {
    const padding = (max - min) * 0.14 || 1
    max += padding
  }
  if (min === max) max = min + 1
  return { min, max }
})

const plot = computed(() => ({
  left: PAD.left,
  right: WIDTH - PAD.right,
  top: PAD.top,
  bottom: HEIGHT.value - PAD.bottom,
  width: WIDTH - PAD.left - PAD.right,
  height: HEIGHT.value - PAD.top - PAD.bottom,
}))

function xFor(t) {
  const { min, max } = timeRange.value
  const p = plot.value
  return p.left + ((t - min) / (max - min || 1)) * p.width
}

function yFor(value) {
  const { min, max } = valueRange.value
  const p = plot.value
  return p.bottom - ((value - min) / (max - min || 1)) * p.height
}

function smoothPath(points) {
  if (!points.length) return ''
  if (points.length === 1) return `M ${points[0].x} ${points[0].y}`
  let d = `M ${points[0].x} ${points[0].y}`
  for (let i = 0; i < points.length - 1; i += 1) {
    const p0 = points[i - 1] || points[i]
    const p1 = points[i]
    const p2 = points[i + 1]
    const p3 = points[i + 2] || p2
    const cp1x = p1.x + (p2.x - p0.x) / 6
    const cp1y = p1.y + (p2.y - p0.y) / 6
    const cp2x = p2.x - (p3.x - p1.x) / 6
    const cp2y = p2.y - (p3.y - p1.y) / 6
    d += ` C ${cp1x.toFixed(2)} ${cp1y.toFixed(2)}, ${cp2x.toFixed(2)} ${cp2y.toFixed(2)}, ${p2.x.toFixed(2)} ${p2.y.toFixed(2)}`
  }
  return d
}

const normalizedSeries = computed(() => {
  return rawSeries.value.map((item, index) => {
    const points = item.rawPoints.map((point) => ({
      t: point.t,
      value: point.y,
      x: xFor(point.t),
      y: yFor(point.y),
    }))
    const path = smoothPath(points)
    const base = yFor(valueRange.value.min)
    const areaPath = points.length
      ? `${path} L ${points[points.length - 1].x.toFixed(2)} ${base.toFixed(2)} L ${points[0].x.toFixed(2)} ${base.toFixed(2)} Z`
      : ''
    const last = points[points.length - 1] || null
    return {
      index,
      name: item.name,
      color: item.color,
      latest: last ? last.value : null,
      latestPoint: last,
      points,
      path,
      areaPath,
      signature: `${points.length}-${last ? `${last.t}-${last.y}` : 'empty'}`,
    }
  })
})

const tickIntervals = computed(() => (props.unit === '%' && props.minY === 0 && props.maxY === 100 ? 5 : 4))

const yTicks = computed(() => {
  const { min, max } = valueRange.value
  const p = plot.value
  const count = tickIntervals.value
  return Array.from({ length: count + 1 }, (_, index) => {
    const value = min + ((max - min) * index) / count
    return {
      y: p.bottom - ((value - min) / (max - min || 1)) * p.height,
      label: formatAxis(value),
    }
  }).reverse()
})

const xTicks = computed(() => {
  const p = plot.value
  const { min, max } = timeRange.value
  const count = 3
  return Array.from({ length: count + 1 }, (_, index) => {
    const time = min + ((max - min) * index) / count
    const x = p.left + (p.width * index) / count
    let anchor = 'middle'
    if (index === 0) anchor = 'start'
    else if (index === count) anchor = 'end'
    return { x, anchor, label: formatAxisTime(time) }
  })
})

function nearestTime(target) {
  const times = allTimes.value
  if (!times.length) return null
  let best = times[0]
  let bestDiff = Math.abs(best - target)
  for (const time of times) {
    const diff = Math.abs(time - target)
    if (diff < bestDiff) {
      best = time
      bestDiff = diff
    }
  }
  return best
}

function pointAt(item, time) {
  if (!item.points.length) return null
  let best = item.points[0]
  let bestDiff = Math.abs(best.t - time)
  for (const point of item.points) {
    const diff = Math.abs(point.t - time)
    if (diff < bestDiff) {
      best = point
      bestDiff = diff
    }
  }
  return best
}

const hoverInfo = computed(() => {
  if (hoverTime.value === null) return null
  const time = hoverTime.value
  const rows = []
  for (const item of normalizedSeries.value) {
    if (!item.points.length) continue
    const point = pointAt(item, time)
    if (!point) continue
    rows.push({
      name: item.name,
      color: item.color,
      value: point.value,
      y: point.y,
      display: formatValue(point.value),
    })
  }
  if (!rows.length) return null
  const x = xFor(time)
  return {
    x,
    xPercent: ((x - plot.value.left) / (plot.value.width || 1)) * 100,
    timeLabel: formatFullTime(time),
    rows,
  }
})

const tooltipStyle = computed(() => {
  if (!hoverInfo.value) return {}
  const pct = Math.min(96, Math.max(2, hoverInfo.value.xPercent))
  return pct > 60
    ? { left: `${pct}%`, transform: 'translateX(calc(-100% - 12px))' }
    : { left: `${pct}%`, transform: 'translateX(12px)' }
})

function onMove(event) {
  if (!svgRef.value || !allTimes.value.length) return
  const rect = svgRef.value.getBoundingClientRect()
  if (!rect.width) return
  const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
  const svgX = ratio * WIDTH
  const p = plot.value
  const clamped = Math.min(p.right, Math.max(p.left, svgX))
  const { min, max } = timeRange.value
  const target = min + ((clamped - p.left) / (p.width || 1)) * (max - min)
  hoverTime.value = nearestTime(target)
}

function onLeave() {
  hoverTime.value = null
}

function formatValue(value) {
  const num = toNumber(value)
  if (num === null) return '—'
  if (props.unit === '%') return `${num.toFixed(2)}%`
  const abs = Math.abs(num)
  let text
  if (abs >= 10000) text = `${(num / 1000).toFixed(1)}k`
  else if (abs >= 100) text = num.toFixed(0)
  else text = num.toFixed(1)
  return props.unit ? `${text}${props.unit}` : text
}

function formatAxis(value) {
  if (props.unit === '%') return `${Math.round(value)}%`
  if (Math.abs(value) >= 10000) return `${(value / 1000).toFixed(0)}k`
  if (Math.abs(value) >= 100) return `${Math.round(value)}`
  return `${Number(value.toFixed(1))}`
}

function formatAxisTime(ms) {
  const date = new Date(ms)
  if (!Number.isFinite(date.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  const span = timeRange.value.max - timeRange.value.min
  if (span > 20 * 3600 * 1000) {
    return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
  }
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function formatFullTime(ms) {
  const date = new Date(ms)
  if (!Number.isFinite(date.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<style scoped>
.metric-chart {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px 10px;
  border: 1px solid #e5e6eb;
  border-radius: 10px;
  background: #fff;
  min-width: 0;
  transition: box-shadow 0.22s ease, border-color 0.22s ease, transform 0.22s ease;
}

.metric-chart:hover {
  border-color: #bedaff;
  box-shadow: 0 6px 20px rgba(22, 93, 255, 0.08);
  transform: translateY(-1px);
}

.chart-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.chart-title-wrap {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.chart-title {
  color: #1d2129;
  font-size: 13px;
  font-weight: 600;
}

.chart-subtitle {
  color: #86909c;
  font-size: 12px;
}

.chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: #4e5969;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.legend-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
}

.chart-body {
  position: relative;
  min-height: 120px;
}

.chart-svg {
  width: 100%;
  height: auto;
  display: block;
  overflow: visible;
}

.grid-line {
  stroke: #e8ecf2;
  stroke-width: 1;
  stroke-dasharray: 3 4;
}

.axis-label {
  fill: #86909c;
  font-size: 10px;
  user-select: none;
}

.area-shape {
  stroke: none;
  animation: area-in 0.45s ease both;
}

.trend-line {
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: draw-line 0.85s cubic-bezier(0.22, 0.61, 0.36, 1) forwards;
}

.crosshair {
  stroke: #94bfff;
  stroke-width: 1;
  stroke-dasharray: 4 4;
}

.pulse-ring {
  animation: pulse-ring 1.8s ease-out infinite;
  transform-box: fill-box;
  transform-origin: center;
}

.chart-tooltip {
  position: absolute;
  top: 6px;
  min-width: 146px;
  padding: 8px 10px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.97);
  box-shadow: 0 8px 24px rgba(29, 33, 41, 0.14);
  pointer-events: none;
  z-index: 3;
  transition: left 0.08s linear, transform 0.08s linear;
}

.tooltip-time {
  margin-bottom: 6px;
  padding-bottom: 6px;
  border-bottom: 1px solid #f2f3f5;
  color: #1d2129;
  font-size: 12px;
  font-weight: 600;
}

.tooltip-row {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #4e5969;
  font-size: 12px;
  line-height: 1.8;
}

.tooltip-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex: none;
}

.tooltip-name {
  flex: 1;
}

.tooltip-value {
  color: #1d2129;
  font-variant-numeric: tabular-nums;
}

.chart-empty {
  padding: 40px 0;
  color: #86909c;
  font-size: 12px;
  text-align: center;
  border: 1px dashed #e5e6eb;
  border-radius: 6px;
}

@keyframes draw-line {
  to {
    stroke-dashoffset: 0;
  }
}

@keyframes area-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

@keyframes pulse-ring {
  0% {
    transform: scale(0.85);
    opacity: 0.34;
  }
  70% {
    transform: scale(1.9);
    opacity: 0;
  }
  100% {
    transform: scale(1.9);
    opacity: 0;
  }
}
</style>
