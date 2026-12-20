import { computed, onMounted, ref } from 'vue'
import { listClusters, listNodes } from '../api/ops.js'

export function useScopeFields(getScopeType) {
  const clusters = ref([])
  const nodes = ref([])
  const clusterOptions = computed(() => clusters.value.map((item) => ({ value: item.id, label: `${item.name}（${item.cluster_code}）` })))
  const nodeOptions = computed(() => nodes.value.map((item) => ({ value: item.id, label: `${item.hostname}（${item.ip}）` })))
  const scopeIdOptions = computed(() => {
    const type = getScopeType()
    if (type === 'cluster') return clusterOptions.value
    if (type === 'node') return nodeOptions.value
    return []
  })
  const scopeIdHint = computed(() => {
    const type = getScopeType()
    if (type === 'global') return '全局作用域无需选择对象'
    if (!scopeIdOptions.value.length) return '暂无可选对象，请先在集群管理或节点管理中创建'
    return type === 'cluster' ? '选择该配置生效的集群' : '选择该配置生效的机器'
  })
  onMounted(async () => {
    try {
      const [clusterPage, nodePage] = await Promise.all([listClusters({ page: 1, page_size: 100 }), listNodes({ page: 1, page_size: 100 })])
      clusters.value = clusterPage.items || []
      nodes.value = nodePage.items || []
    } catch {
      clusters.value = []
      nodes.value = []
    }
  })
  return { scopeIdOptions, scopeIdHint, clusters, nodes }
}
