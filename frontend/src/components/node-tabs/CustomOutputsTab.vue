<template>
  <section v-loading="loading" class="custom-tab">
    <div class="tab-toolbar">
      <span class="toolbar-caption">
        自定义采集项输出（{{ data?.collected_at ? `采集时间：${formatDateTime(data.collected_at)}` : '暂无采集时间' }}）
      </span>
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="tab-alert" />

    <template v-if="data && data.items.length">
      <div v-for="item in data.items" :key="item.id" class="output-card">
        <div class="output-head">
          <div>
            <span class="output-label">{{ item.item_label }}</span>
            <el-tag type="info" effect="plain" size="small" class="output-tag">{{ item.item_key }}</el-tag>
          </div>
          <div class="output-meta">
            <span>解析方式：{{ parserLabel(item.parser_key) }}</span>
            <span>采集时间：{{ formatDateTime(item.collected_at) }}</span>
          </div>
        </div>
        <code class="output-command">{{ item.command_text }}</code>
        <pre class="output-raw">{{ item.raw_text || '（命令无输出）' }}</pre>
      </div>
    </template>
    <el-empty
      v-else-if="!loading && !error"
      description="暂无自定义采集结果（在采集模板中启用原文快照类或自定义采集项并完成采集后可见）"
      :image-size="70"
    />
  </section>
</template>

<script setup>
import { watch } from 'vue'
import { listNodeCustomOutputs } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import { formatDateTime } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const { data, loading, error, load, reset } = useAsyncResource(listNodeCustomOutputs)
const PARSER_LABELS = {
  raw: '原文快照',
  dmesg: '内核日志事件',
  log_events: '系统日志事件',
  ipmi_sel: 'IPMI SEL 事件',
}

function parserLabel(parser) {
  return PARSER_LABELS[parser] || parser || '原文快照'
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
.custom-tab {
  min-height: 260px;
}

.tab-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.toolbar-caption {
  color: #86909c;
  font-size: 13px;
}

.tab-alert {
  margin-bottom: 14px;
}

.output-card {
  padding: 12px 14px;
  margin-bottom: 12px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.output-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.output-label {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
  margin-right: 8px;
}

.output-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.output-meta {
  display: flex;
  gap: 12px;
  color: #86909c;
  font-size: 12px;
}

.output-command {
  display: block;
  padding: 6px 8px;
  margin-bottom: 8px;
  border-radius: 4px;
  background: #f2f3f5;
  color: #4e5969;
  font-size: 12px;
  word-break: break-all;
}

.output-raw {
  max-height: 260px;
  margin: 0;
  padding: 10px;
  overflow: auto;
  border-radius: 4px;
  background: #1d2129;
  color: #e5e6eb;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
