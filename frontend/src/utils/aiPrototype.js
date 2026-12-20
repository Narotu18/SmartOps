const CATEGORY_RULES = [
  {
    key: 'disk',
    pattern: /(disk|smart|磁盘|硬盘|挂载|文件系统|fs_|raid|阵列|inode)/i,
    title: '磁盘或阵列异常',
    cause: [
      '磁盘介质或阵列成员出现健康异常，需优先确认是否发生预测性故障或掉盘。',
      '文件系统写满或 inode 耗尽，可能引起服务写入失败与进程异常。',
      '阵列控制器、线缆或背板链路异常，可能造成 IO 延迟升高或重复告警。',
    ],
    steps: [
      '确认告警节点与磁盘设备编号，优先在维护窗口备份关键数据。',
      '检查磁盘健康输出（SMART 自检结果、RAID 阵列状态与成员状态）。',
      '检查挂载点使用率与 inode 使用率，定位异常增长目录或大文件。',
      '若为预测性故障或阵列降级，联系硬件厂商并准备更换备件。',
    ],
    verify: '更换或清理完成后，重新执行一次采集，确认磁盘健康计数恢复为 0 且阵列状态正常。',
  },
  {
    key: 'memory',
    pattern: /(memory|edac|内存|ecc|ce_count|ue_count|oom|杀进程)/i,
    title: '内存硬件或容量异常',
    cause: [
      '内存条出现可纠正或不可纠正 ECC 错误，可能对应内存条、插槽或主板问题。',
      '业务内存占用过高触发 OOM，导致关键进程被系统终止。',
      '内核或驱动兼容性问题引起内存错误计数持续增长。',
    ],
    steps: [
      '确认错误发生在哪个内存控制器（mc）与 DIMM 槽位，记录增长速率。',
      '不可纠正错误（UE）建议尽快安排停机检修并更换内存条。',
      '可纠正错误（CE）先观察是否持续增长，同时保留 EDAC 日志用于厂商报修。',
      '如存在 OOM，结合内存趋势排查高占用进程并评估扩容或限流。',
    ],
    verify: '处理完成后观察 EDAC 计数不再增长，OOM 记录不再新增，关键服务运行正常。',
  },
  {
    key: 'cpu',
    pattern: /(cpu|负载|load|使用率|iowait|steal|进程|卡顿)/i,
    title: 'CPU 使用率或负载异常',
    cause: [
      '业务流量突增或批处理任务叠加，导致 CPU 使用率持续偏高。',
      'IO 等待或锁竞争导致负载升高，但实际 CPU 利用率未必很高。',
      '异常进程、定时任务或资源泄漏导致单核持续满载。',
    ],
    steps: [
      '确认节点名称、告警时间与持续时长，对比最近 1 小时 CPU 与负载趋势。',
      '排查 CPU 使用率最高的进程，确认是否属于业务正常任务。',
      '区分用户态、系统态与 iowait 占比，定位计算瓶颈或 IO 瓶颈。',
      '必要时迁移部分业务或临时限流，避免影响核心服务。',
    ],
    verify: '调整后观察连续 15 分钟 CPU 使用率与负载回落至基线范围，业务响应时间恢复正常。',
  },
  {
    key: 'event',
    pattern: /(log|kernel|dmesg|journal|error|内核|日志|报错|异常|事件)/i,
    title: '系统日志或内核事件异常',
    cause: [
      '内核或系统服务输出错误日志，通常由硬件、驱动、文件系统或网络异常触发。',
      '部分日志属于已知噪声或周期任务输出，需要结合关键字与新增事件过滤。',
      '同一故障可能连续产生多条日志，需要按时间窗口与节点聚合判断。',
    ],
    steps: [
      '确认报错首次出现时间、影响节点与是否持续新增。',
      '提取报错关键字与附近上下文，核对是否有硬件或服务同时异常。',
      '对已知噪声日志建立排除规则，对真实故障建立告警规则。',
      '若错误持续增长，结合节点详情中的采集结果与风险事件进一步定位。',
    ],
    verify: '修正后确认相同错误不再新增；若属于已知噪声，确认告警规则已加入排除关键字。',
  },
]

const DEFAULT_RULE = {
  key: 'general',
  title: '待进一步确认的运行异常',
  cause: [
    '当前信息不足以直接定位唯一根因，需要结合节点状态、采集指标与最近变更判断。',
    '可能存在资源瓶颈、配置变更或外部依赖异常，建议先缩小影响范围。',
  ],
  steps: [
    '补充告警来源、发生时间、影响节点与已执行过的处理步骤。',
    '查看该节点最近一次采集结果、指标趋势与新增错误日志。',
    '如已变更配置或发布版本，优先对比变更时间线并准备回滚方案。',
  ],
  verify: '补充信息后重新发起分析，确认告警不再持续新增并观察关键指标恢复情况。',
}

function pickRule(text) {
  const match = CATEGORY_RULES.find((rule) => rule.pattern.test(text))
  return match || DEFAULT_RULE
}

function extractEvidence(text) {
  const lines = String(text || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith('请分析') && !line.startsWith('请结合'))
  const picked = lines.filter((line) => (
    /(error|failed|fail|crit|warn|oom|smart|edac|ecc|disk|fs|raid|cpu|load|异常|告警|错误|超时|拒绝)/i.test(line)
  ))
  return (picked.length ? picked : lines).slice(0, 6)
}

function describeAttachments(attachments = []) {
  if (!attachments.length) return ''
  const images = attachments.filter((item) => item.kind === 'image')
  const files = attachments.filter((item) => item.kind !== 'image')
  const parts = []
  if (images.length) parts.push(`图片 ${images.length} 张（原型演示阶段未执行图像识别，接入多模态模型后可识别截图内容）`)
  if (files.length) parts.push(`文件 ${files.length} 个：${files.map((item) => item.name).join('、')}`)
  return parts.join('；')
}

export function buildPrototypeAnalysis({ prompt = '', attachments = [], historyText = '', modelLabel = '' }) {
  const combined = `${prompt}\n${historyText}`
  const rule = pickRule(combined)
  const evidence = extractEvidence(combined)
  const attachmentText = describeAttachments(attachments)
  const lines = []
  lines.push(`> 原型演示分析：当前页面未接入真实模型${modelLabel ? `（已选择：${modelLabel}）` : ''}，以下结果由内置规则生成，用于预览产品交互与报告结构；接入真实模型后将结合告警详情、上传文件与多轮上下文输出。`)
  lines.push('')
  lines.push(`### 初步判断`)
  lines.push(`根据已提供的信息，优先排查方向为：**${rule.title}**。`)
  lines.push('')
  lines.push('### 关键证据')
  if (evidence.length) {
    evidence.forEach((line) => lines.push(`- \`${line.replace(/`/g, "'").slice(0, 160)}\``))
  } else {
    lines.push('- 当前未提供可提取的日志或告警原文，建议先通过“导入告警”或“录入日志”补充。')
  }
  if (attachmentText) lines.push(`- 附件情况：${attachmentText}`)
  lines.push('')
  lines.push('### 可能原因')
  rule.cause.forEach((item, index) => lines.push(`${index + 1}. ${item}`))
  lines.push('')
  lines.push('### 建议处置步骤')
  rule.steps.forEach((item, index) => lines.push(`${index + 1}. ${item}`))
  lines.push('')
  lines.push('### 验证与后续观察')
  lines.push(rule.verify)
  lines.push('')
  lines.push('> 提示：以上处置建议仅用于辅助排障，执行重启、清理、更换硬件等操作前请先在测试环境或维护窗口确认。')
  return lines.join('\n')
}

export function renderMarkdownLite(text) {
  const escapeHtml = (value) => String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
  const inline = (value) => escapeHtml(value)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  const imageLine = (line) => {
    const match = String(line).trim().match(/^!\[([^\]]*)\]\((data:image\/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+)\)$/)
    if (!match) return ''
    return `<img class="md-image" src="${match[2]}" alt="${escapeHtml(match[1] || '图片')}" />`
  }
  return String(text || '')
    .split(/\r?\n/)
    .map((line) => {
      if (!line.trim()) return '<div class="md-gap"></div>'
      const imageHtml = imageLine(line)
      if (imageHtml) return imageHtml
      if (line.startsWith('### ')) return `<h4>${inline(line.slice(4))}</h4>`
      if (line.startsWith('## ')) return `<h3>${inline(line.slice(3))}</h3>`
      if (line.startsWith('> ')) return `<blockquote>${inline(line.slice(2))}</blockquote>`
      if (/^\d+\.\s/.test(line)) return `<div class="md-step">${inline(line)}</div>`
      if (line.startsWith('- ')) return `<div class="md-bullet">${inline(line)}</div>`
      return `<p>${inline(line)}</p>`
    })
    .join('')
}
