<template>
  <div>
    <el-card class="page-card" header="数据更新（每日 17:00 自动 / 手动触发）">
      <div style="display:flex; gap:12px; align-items:center; flex-wrap:wrap">
        <el-button type="primary" :loading="updating" @click="triggerUpdate">触发增量更新链</el-button>
        <span class="text-muted">回补 → 分析重算 → 推理服务重载 → 预测缓存清理（后台执行，约 1-2 分钟）</span>
        <el-button @click="loadTasks" :loading="tasksLoading">刷新任务日志</el-button>
      </div>
      <el-alert v-if="updateMsg" :title="updateMsg" :type="updateOk ? 'success' : 'error'" style="margin-top: 12px" />
    </el-card>

    <el-card class="page-card" header="任务日志（task_log）">
      <el-table :data="tasks" size="small" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="task_type" label="类型" width="140" />
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="row.status === 'SUCCESS' ? 'success' : row.status === 'PARTIAL' ? 'warning' : 'danger'" size="small">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="trigger_by" label="触发方" width="160" />
        <el-table-column prop="started_at" label="开始" width="170" />
        <el-table-column prop="finished_at" label="结束" width="170" />
        <el-table-column prop="error_msg" label="备注（WARN/复核记录）" show-overflow-tooltip />
      </el-table>
    </el-card>

    <el-card class="page-card" header="模型管理（注册中心上下线，联动推理服务热加载）">
      <el-table :data="models" size="small" stripe>
        <el-table-column prop="model_id" label="模型" width="160" />
        <el-table-column prop="model_type" label="类型" width="140" />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'ACTIVE' ? 'success' : 'info'" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="feature_version" label="特征版本" width="100" />
        <el-table-column prop="train_window" label="训练窗口" width="200" />
        <el-table-column label="RMSE (bp)" width="110">
          <template #default="{ row }">{{ rmseOf(row) }}</template>
        </el-table-column>
        <el-table-column label="操作">
          <template #default="{ row }">
            <el-button v-if="row.status !== 'ACTIVE'" size="small" type="success" :disabled="changing" @click="toggle(row)">上线</el-button>
            <el-button v-else size="small" type="danger" plain :disabled="changing" @click="toggle(row)">下线</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="text-muted" style="margin-top: 8px">
        上线后自动通知 model-service 热加载（/internal/reload），加载完成后可在预测页使用。
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api'
import { useAppStore } from '../stores/app'
import { onBeforeUnmount } from 'vue'

const store = useAppStore()
const timers = new Set()
function refreshAfter(delay) {
  const timer = setTimeout(() => { timers.delete(timer); loadTasks() }, delay)
  timers.add(timer)
}
onBeforeUnmount(() => timers.forEach(clearTimeout))

const updating = ref(false)
const updateMsg = ref('')
const updateOk = ref(true)
const tasks = ref([])
const tasksLoading = ref(false)
const models = ref(store.models)

function rmseOf(row) {
  try { return JSON.parse(row.metrics_summary)?.rmse_bp ?? '—' } catch { return '—' }
}

async function triggerUpdate() {
  updating.value = true
  updateMsg.value = ''
  try {
    const resp = await api.dataUpdate()
    updateOk.value = true
    updateMsg.value = '已提交后台执行：' + (resp?.data?.message || resp?.message || 'ok')
    refreshAfter(3000)
    refreshAfter(90000)
  } catch (e) {
    updateOk.value = false
    updateMsg.value = '触发失败：' + (e?.response?.data?.message || e.message)
  } finally {
    updating.value = false
  }
}

async function loadTasks() {
  tasksLoading.value = true
  try {
    tasks.value = (await api.tasks(30)).data || []
  } catch {
    tasks.value = []
  } finally {
    tasksLoading.value = false
  }
}

const changing = ref(false)
async function toggle(row) {
  if (changing.value) return
  changing.value = true
  try {
    const active = row.status === 'ACTIVE'
    await (active ? api.modelDeactivate : api.modelActivate)(row.model_id)
    store.models = models.value = (await api.models()).data || []
    ElMessage.success(row.model_id + (active ? ' 已下线' : ' 已上线'))
  } catch {
    // 接口错误由统一拦截器提示
  } finally {
    changing.value = false
  }
}

onMounted(loadTasks)
</script>
