<template>
  <div class="clusters-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">集群管理</h2>
        <p class="page-subtitle">独立维护环境分组和机器归属；停用集群会阻止其下机器执行采集</p>
      </div>
      <div>
        <el-button :loading="loading" @click="refresh">刷新</el-button>
        <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">新建集群</el-button>
      </div>
    </div>
    <el-card shadow="never" class="content-card">
      <el-form inline class="query-form" @submit.prevent>
        <el-form-item label="环境">
          <el-select v-model="filters.env" clearable placeholder="全部环境">
            <el-option label="生产环境" value="prod" />
            <el-option label="预发环境" value="staging" />
            <el-option label="测试环境" value="test" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部状态">
            <el-option label="启用" :value="true" />
            <el-option label="停用" :value="false" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="search">查询</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="error" :title="errorText(error)" type="error" :closable="false" />
      <el-table v-else :data="items" v-loading="loading" row-key="id">
        <el-table-column prop="cluster_code" label="集群编码" min-width="150" />
        <el-table-column prop="name" label="集群名称" min-width="160" />
        <el-table-column label="环境" width="110">
          <template #default="{ row }"><el-tag>{{ envNames[row.env] || row.env }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="region" label="区域" min-width="110"><template #default="{ row }">{{ row.region || '-' }}</template></el-table-column>
        <el-table-column prop="owner" label="负责人" min-width="110"><template #default="{ row }">{{ row.owner || '-' }}</template></el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }"><el-tag :type="row.status ? 'success' : 'info'">{{ row.status ? '启用' : '停用' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="操作" width="290" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="viewNodes(row)">查看机器</el-button>
            <el-button link type="primary" :disabled="!store.canOperate" @click="openEdit(row)">编辑</el-button>
            <el-button link :type="row.status ? 'warning' : 'success'" :loading="statusSavingId === row.id" :disabled="!store.canOperate || deletingId !== null || (statusSavingId !== null && statusSavingId !== row.id)" @click="toggleStatus(row)">{{ row.status ? '停用' : '启用' }}</el-button>
            <el-button link type="danger" :loading="deletingId === row.id" :disabled="!store.canOperate || statusSavingId !== null || (deletingId !== null && deletingId !== row.id)" @click="removeCluster(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无集群，请先创建集群">
            <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">新建集群</el-button>
          </el-empty>
        </template>
      </el-table>
      <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :total="total" :page-sizes="[20, 50, 100]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="changePageSize" />
    </el-card>
    <ClusterFormDialog v-model="dialogVisible" :cluster="selectedCluster" @saved="handleSaved" />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import ClusterFormDialog from '../components/clusters/ClusterFormDialog.vue'
import { listClusters, updateCluster, deleteCluster } from '../api/ops.js'
import { useQueryPage } from '../composables/useQueryPage.js'
import { useUserStore } from '../stores/user.js'
import { errorText } from '../utils/contracts.js'

const router = useRouter()
const store = useUserStore()
const envNames = { prod: '生产环境', staging: '预发环境', test: '测试环境' }
const filters = reactive({ env: '', status: '' })
const dialogVisible = ref(false)
const selectedCluster = ref(null)
const statusSavingId = ref(null)
const deletingId = ref(null)
const { items, total, page, pageSize, loading, error, load, changePageSize } = useQueryPage(listClusters)
function refresh() { return load() }
function search() { return load(1, filters) }
function reset() { filters.env = ''; filters.status = ''; return load(1, filters) }
function openCreate() { selectedCluster.value = null; dialogVisible.value = true }
function openEdit(cluster) { selectedCluster.value = cluster; dialogVisible.value = true }
function viewNodes(cluster) { return router.push({ path: '/nodes', query: { cluster_id: cluster.id } }) }
function handleSaved(cluster) {
  ElMessage.success(selectedCluster.value ? '集群修改成功' : '集群创建成功')
  selectedCluster.value = cluster
  return refresh()
}
async function toggleStatus(cluster) {
  const nextStatus = !cluster.status
  if (!nextStatus) {
    try {
      await ElMessageBox.confirm('停用后，该集群下的机器将不能执行采集。确定停用吗？', '停用集群', { type: 'warning' })
    } catch {
      return
    }
  }
  statusSavingId.value = cluster.id
  try {
    await updateCluster(cluster.id, { status: nextStatus })
    ElMessage.success(nextStatus ? '集群已启用' : '集群已停用')
    await refresh()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    statusSavingId.value = null
  }
}
async function removeCluster(cluster) {
  if (deletingId.value !== null) return
  try {
    await ElMessageBox.confirm(`仅允许删除没有有效节点的集群。删除后保留历史记录，确定删除“${cluster.name}”吗？`, '删除集群', { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  deletingId.value = cluster.id
  try {
    await deleteCluster(cluster.id)
    ElMessage.success('集群已删除')
    if (items.value.length === 1 && page.value > 1) await load(page.value - 1)
    else await refresh()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    deletingId.value = null
  }
}
onMounted(() => load(1, filters))
</script>

<style scoped>
.clusters-page {
  padding: 20px;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-title {
  margin: 0;
  color: #1d2129;
  font-size: 20px;
  font-weight: 600;
}

.page-subtitle {
  margin: 6px 0 0;
  color: #86909c;
  font-size: 13px;
}

.query-form {
  margin-bottom: 8px;
}

.query-form :deep(.el-select) {
  width: 180px;
}

.el-pagination {
  justify-content: flex-end;
  margin-top: 18px;
}
</style>
