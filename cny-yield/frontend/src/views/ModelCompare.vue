<template>
  <div>
    <el-card class="page-card" header="滚动验证实验 · 点击记录查看指标明细">
      <el-table :data="experiments" size="small" stripe highlight-current-row @current-change="selectExp">
        <el-table-column prop="exp_id" label="ID" width="70" />
        <el-table-column prop="model_id" label="模型" width="150" />
        <el-table-column prop="feature_version" label="特征版本" width="110" />
        <el-table-column prop="data_snapshot_version" label="数据版本" width="100" />
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="总体 RMSE (bp)">
          <template #default="{ row }">{{ overallOf(row)?.rmse_bp ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="总体 MAE (bp)">
          <template #default="{ row }">{{ overallOf(row)?.mae_bp ?? '—' }}</template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card class="page-card" v-if="detail" :header="`实验 #${detail.exp_id}（${detail.model_id}）—— 分切片指标`">
      <el-tabs v-model="tab">
        <el-tab-pane label="分期限" name="mat">
          <el-table :data="sliceRows('by_maturity')" size="small" stripe>
            <el-table-column prop="key" label="期限" width="100" />
            <el-table-column prop="n" label="样本数" width="100" />
            <el-table-column prop="rmse_bp" label="RMSE (bp)" width="120" />
            <el-table-column prop="mae_bp" label="MAE (bp)" width="120" />
            <el-table-column prop="mape_pct" label="MAPE %" width="100" />
            <el-table-column prop="direction_hit" label="方向命中率" />
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="分状态" name="state">
          <el-table :data="sliceRows('by_state')" size="small" stripe>
            <el-table-column prop="key" label="状态" width="140" />
            <el-table-column prop="n" label="样本数" width="100" />
            <el-table-column prop="rmse_bp" label="RMSE (bp)" width="120" />
            <el-table-column prop="mae_bp" label="MAE (bp)" width="120" />
            <el-table-column prop="mape_pct" label="MAPE %" width="100" />
            <el-table-column prop="direction_hit" label="方向命中率" />
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="分预测期" name="h">
          <el-table :data="sliceRows('by_horizon')" size="small" stripe>
            <el-table-column prop="key" label="h（交易日）" width="120" />
            <el-table-column prop="n" label="样本数" width="100" />
            <el-table-column prop="rmse_bp" label="RMSE (bp)" width="120" />
            <el-table-column prop="mae_bp" label="MAE (bp)" width="120" />
            <el-table-column prop="mape_pct" label="MAPE %" width="100" />
            <el-table-column prop="direction_hit" label="方向命中率" />
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="DM 检验汇总" name="dm">
          <el-table :data="dmRows" size="small" stripe>
            <el-table-column prop="pair" label="模型对（前者损失更小 = 前者更准）" min-width="260" />
            <el-table-column prop="tests" label="检验数" width="100" />
            <el-table-column prop="m1_sq_loss_smaller" label="前者更准（切片数）" width="150" />
            <el-table-column prop="significant_at_5pct" label="5% 水平显著" width="130" />
          </el-table>
          <div class="text-muted" style="margin-top:8px">
            DM：损失差 HAC 修正 t 检验（Newey-West，滞后 h−1）。显著次数按单项检验统计。
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api'
import { latestRequest } from '../lib/market'
const start = latestRequest()

const experiments = ref([])
const detail = ref(null)
const tab = ref('mat')
const dmRows = ref([])

function overallOf(row) {
  try { return JSON.parse(row.metrics_json).overall } catch { return null }
}

function sliceRows(field) {
  const m = detail.value?.metrics
  if (!m || !m[field]) return []
  return Object.entries(m[field]).map(([key, v]) => ({ key, ...v }))
}

async function selectExp(row) {
  if (!row) return
  const current = start()
  detail.value = null
  dmRows.value = []
  const [resp,dm] = await Promise.all([
    api.experiment(row.exp_id).catch(() => null), api.dmMatrix(row.exp_id).catch(() => null),
  ])
  if (!current()) return
  detail.value = resp?.data
  dmRows.value = dm
    ? Object.entries(dm.data?.dm?.summary || {}).map(([pair, s]) => ({ pair, ...s }))
    : []
}

onMounted(async () => {
  const resp = await api.experiments().catch(() => null)
  experiments.value = resp?.data || []
  if (experiments.value.length) selectExp(experiments.value[0])
})
</script>
