<template>
  <div>
    <el-card class="page-card">
      <div style="display:flex; gap:16px; align-items:center; flex-wrap:wrap">
        <el-radio-group v-model="range">
          <el-radio-button value="1y">近1年</el-radio-button>
          <el-radio-button value="3y">近3年</el-radio-button>
          <el-radio-button value="5y">近5年</el-radio-button>
          <el-radio-button value="all">全部</el-radio-button>
        </el-radio-group>
        <el-select v-model="selectedMats" multiple collapse-tags placeholder="选择期限" style="width:min(100%,380px)">
          <el-option v-for="m in store.maturities" :key="m.maturity_code"
                     :value="m.maturity_code" :label="m.label" />
        </el-select>
        <el-button :disabled="loading || failed || !selectedMats.length" @click="exportCurve">导出所选期限</el-button>
      </div>
    </el-card>

    <div v-if="failed" role="alert" class="notice">未能获取曲线数据。<button class="link-button" @click="load">重试</button></div>
    <el-card class="page-card" header="到期收益率（%） · 红色底纹为上行期，绿色为下行期">
      <div v-if="!selectedMats.length" class="empty">请至少选择一个期限</div>
      <div v-show="selectedMats.length" ref="trendEl" class="chart-box tall"></div>
    </el-card>

    <el-row :gutter="16">
      <el-col :span="12">
        <el-card class="page-card" header="Nelson-Siegel 三因子（水平/斜率/曲率）">
          <div ref="factorEl" class="chart-box"></div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card class="page-card" header="期限利差（10Y−1Y 与 30Y−3M）">
          <div ref="spreadEl" class="chart-box"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="page-card" header="跨期限相关矩阵（近 60 个交易日单日变动的 Pearson 相关）">
      <div v-if="corrFailed" class="empty">相关矩阵暂不可用 <button class="link-button" @click="loadCorr">重试</button></div>
      <div v-show="!corrFailed" ref="corrEl" class="chart-box"></div>
    </el-card>
  </div>
</template>

<script setup>
import { downloadCsv } from '../lib/csv'
const loading = ref(true)
function exportCurve() {
  const codes = selectedMats.value
  const { dates, lines } = alignCurves(daily, codes)
  const rows = dates.map((day, i) => [day, ...lines.map(series => series[i])])
  downloadCsv('收益率-' + range.value, [['交易日', ...codes.map(c => c + ' (%)')], ...rows])
}

import { dateBefore, latestRequest, finite, format } from '../lib/market'
import { alignCurves } from '../lib/curve'
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import api from '../api'
import { useAppStore } from '../stores/app'
import { useChart } from '../composables/useChart'

const store = useAppStore()
const range = ref('1y')
const selectedMats = ref(['3M', '1Y', '10Y', '30Y'])

const MAT_COLOR = { '3M': '#d59328', '6M': '#67c23a', '1Y': '#5265b7', '3Y': '#f56c6c', '5Y': '#909399', '7Y': '#9a67ea', '10Y': '#007d79', '30Y': '#ca5366' }

let daily = {}      // maturity -> rows
let shape = []      // rows

function fromDate() {
  if (range.value === 'all') return '2000-01-01'
  const years = { '1y': 1, '3y': 3, '5y': 5 }[range.value]
  return dateBefore(store.dataMeta?.max_date, years * 12)
}

const start = latestRequest()
const failed = ref(false)
async function load() {
  const current = start()
  const mats = store.maturities.map(m => m.maturity_code)
  const from = fromDate()
  const end = store.dataMeta?.max_date
  loading.value = true
  failed.value = false
  try {
    const [curves, factors] = await Promise.all([
      Promise.all(mats.map(m => api.curveDaily(m, from, end))), api.curveShape(from, end),
    ])
    if (!current()) return
    daily = Object.fromEntries(mats.map((m, i) => [m, curves[i].data || []]))
    shape = factors.data || []
  } catch {
    if (!current()) return
    daily = {}
    shape = []
    failed.value = true
  }
  loading.value = false
  renderTrend()
  renderFactor()
  renderSpread()
}

// 走势叠加 + 状态分段背景
const { el: trendEl, render: renderTrend } = useChart(() => {
  const mats = selectedMats.value.filter((m) => daily[m]?.length)
  const { dates, lines } = alignCurves(daily, mats)
  const stateMap = Object.fromEntries(shape.map((r) => [String(r.trade_date), r.state_label]))
  // 连续同状态日期段 → markArea
  const areas = []
  let cur = null
  for (const d of dates) {
    const s = stateMap[d] || 'FLAT'
    if (!cur || cur.state !== s) {
      if (cur) areas.push([{ xAxis: cur.from }, { xAxis: cur.to }])
      cur = { state: s, from: d, to: d }
    } else cur.to = d
  }
  if (cur) areas.push([{ xAxis: cur.from }, { xAxis: cur.to }])
  const colorOf = (s) => (s === 'UP' ? 'rgba(192,57,43,0.07)' : s === 'DOWN' ? 'rgba(39,174,96,0.07)' : 'rgba(0,0,0,0)')
  const markAreaData = areas.map((a) => {
    const c = colorOf(stateMap[a[0].xAxis])
    return [{ xAxis: a[0].xAxis, itemStyle: { color: c } }, { xAxis: a[1].xAxis, itemStyle: { color: c } }]
  })
  const series = mats.map((m, i) => ({
    name: m, type: 'line', showSymbol: false,
    data: lines[i],
    lineStyle: { width: 1.6, color: MAT_COLOR[m] }, itemStyle: { color: MAT_COLOR[m] },
  }))
  if (series.length) series[0].markArea = { silent: true, data: markAreaData }
  return {
    grid: { left: 50, right: 20, top: 42, bottom: 30 },
    tooltip: { trigger: 'axis', valueFormatter: v => format(v, 4, '%') },
    legend: { type:'scroll', top:0 },
    xAxis: { type: 'category', data: dates, boundaryGap: false },
    yAxis: { type: 'value', scale: true, axisLabel: { formatter: (v) => v + '%' } },
    series,
  }
}, { immediate: false })

// NS 三因子
const { el: factorEl, render: renderFactor } = useChart(() => ({
  grid: { left: 50, right: 20, top: 42, bottom: 30 },
  tooltip: { trigger: 'axis' },
  legend: { type:'scroll', top: 0, data: ['水平 β0', '斜率 β1', '曲率 β2'] },
  xAxis: { type: 'category', data: shape.map((r) => String(r.trade_date)), boundaryGap: false },
  yAxis: { type: 'value', scale: true, axisLabel: { formatter: (v) => v + '%' } },
  series: [
    { name: '水平 β0', type: 'line', showSymbol: false, data: shape.map((r) => r.level), lineStyle: { width: 1.8 } },
    { name: '斜率 β1', type: 'line', showSymbol: false, data: shape.map((r) => r.slope), lineStyle: { width: 1.8 } },
    { name: '曲率 β2', type: 'line', showSymbol: false, data: shape.map((r) => r.curvature), lineStyle: { width: 1.8 } },
  ],
}), { immediate: false })

// 期限利差
const { el: spreadEl, render: renderSpread } = useChart(() => ({
  grid: { left: 50, right: 20, top: 42, bottom: 30 },
  tooltip: { trigger: 'axis', valueFormatter: v => finite(v) ? format(v * 100, 2, ' bp') : '—' },
  legend: { type:'scroll', top:0 },
  xAxis: { type: 'category', data: shape.map((r) => String(r.trade_date)), boundaryGap: false },
  yAxis: { type: 'value', axisLabel: { formatter: (v) => (v * 100).toFixed(0) + 'bp' } } ,
  series: [
    { name: '10Y−1Y', type: 'line', showSymbol: false, data: shape.map((r) => r.spread_10y_1y), lineStyle: { width: 1.8 } },
    { name: '30Y−3M', type: 'line', showSymbol: false, data: shape.map((r) => r.spread_30y_3m), lineStyle: { width: 1.8 } },
  ],
}), { immediate: false })

// 相关矩阵热力图
const corrFailed = ref(false)
let corr = null
const { el: corrEl, render: renderCorr } = useChart(() => {
  const mats = corr?.maturities || []
  const data = []
  ;(corr?.matrix || []).forEach((row, i) => row.forEach((v, j) => finite(v) && data.push([i, j, +Number(v).toFixed(3)])))
  return {
    grid: { left: 36, right: 12, top: 10, bottom: 80 },
    tooltip: { position: 'top', formatter: (p) => `${mats[p.data[0]]} × ${mats[p.data[1]]}：${p.data[2]}` },
    xAxis: { type: 'category', data: mats },
    yAxis: { type: 'category', data: mats },
    visualMap: { min: -1, max: 1, calculable: true, orient:'horizontal', left:'center', bottom:0, inRange: { color: ['#ec9561', '#f7fafc', '#53b7ae'] } },
    series: [{ type: 'heatmap', data, label: { show: true, fontSize: 10 }, labelLayout: { hideOverlap: true } }],
  }
}, { immediate: false })

async function loadCorr() {
  corrFailed.value = false
  try {
    corr = (await api.correlation(60)).data
    renderCorr()
  } catch {
    corr = null
    corrFailed.value = true
  }
}
onMounted(() => Promise.all([load(), loadCorr()]))

onBeforeUnmount(start)
watch(range, load)
watch(selectedMats, renderTrend, { deep:true, flush:"post" })
</script>
