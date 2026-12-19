<template>
  <section class="panel controls">
    <div class="filter">
      <label>国债期限</label>
      <el-select v-model="form.maturity_code" aria-label="国债期限">
        <el-option v-for="m in store.maturities" :key="m.maturity_code" :value="m.maturity_code" :label="m.label" />
      </el-select>
    </div>
    <div class="filter">
      <label>预测模型</label>
      <el-select v-model="form.model_id" aria-label="预测模型" placeholder="请选择模型">
        <el-option v-for="m in store.activeModels" :key="m.model_id" :value="m.model_id" :label="m.model_id" />
      </el-select>
    </div>
    <div class="filter">
      <label>预测期</label>
      <el-radio-group v-model="form.horizon" aria-label="预测期">
        <el-radio-button v-for="h in [1,5,10]" :key="h" :value="h" :disabled="!horizons.includes(h)">{{ h }} 日</el-radio-button>
      </el-radio-group>
    </div>
    <el-button type="primary" :disabled="!valid" :loading="busy" @click="predict">获取预测</el-button>
  </section>

  <div v-if="!valid" class="empty">当前暂无可用的期限或模型，请检查数据和模型状态。</div>
  <div v-else-if="busy" class="skeleton" role="status">正在获取收益率预测…</div>
  <section v-else-if="error" class="notice" role="alert">未能获取当前条件的预测，请重新尝试。</section>
  <div v-else-if="result" class="board">
    <section class="panel">
      <header class="panel-head">
        <h2>{{ store.maturityLabels[result.maturity_code] }}期国债</h2>
        <el-tag :type="result.degraded ? 'warning' : 'info'">{{ result.degraded ? '降级 · 历史结果' : result.from_cache ? '缓存结果' : '即时推理' }}</el-tag>
      </header>
      <div class="estimate">
        {{ result.horizon }} 个交易日后 · 预测收益率
        <strong>{{ format(result.ytm_pred, 4, '%') }}</strong>
        <span :class="tone(result.chg_bp_pred)">较基准日 {{ change(result.chg_bp_pred, ' bp') }}</span>
      </div>
      <dl>
        <dt>90% 预测区间</dt>
        <dd>{{ format(result.interval_low, 4, '%') }} 至 {{ format(result.interval_high, 4, '%') }}</dd>
        <dt>基准日</dt><dd>{{ result.as_of_date }}</dd>
        <dt>模型</dt><dd>{{ result.model_id }}</dd>
      </dl>
      <div v-if="result.degraded" class="notice">推理服务暂不可用，当前展示最近一次成功的预测。</div>
    </section>
    <section class="panel">
      <header class="panel-head"><h2>收益率走势与预测</h2><span class="text-muted">基准日前两年 · 右端为预测值</span></header>
      <div v-if="history.length" ref="chartEl" class="chart-box" role="img" aria-label="历史收益率和预测点"></div>
      <div v-else class="empty">该基准日暂无可展示的历史走势</div>
    </section>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAppStore } from '../stores/app'
import { yieldDomain } from '../lib/curve'
import { useChart } from '../composables/useChart'
import { latestRequest, dateBefore, finite, change, format, tone } from '../lib/market'
import api from '../api'

const store = useAppStore()
const requested = useRoute().query.term
const form = reactive({
  maturity_code: store.maturityLabels[requested] ? requested : store.maturityLabels['10Y'] ? '10Y' : store.maturities[0]?.maturity_code,
  model_id: store.activeModels[0]?.model_id,
  horizon: 5,
})
const horizons = computed(() => {
  const model = store.activeModels.find(m => m.model_id === form.model_id)
  return String(model?.horizons || '1,5,10').match(/\d+/g)?.map(Number) || []
})
const valid = computed(() => form.maturity_code && form.model_id && horizons.value.includes(form.horizon))
const result = ref(null)
const history = ref([])
const busy = ref(false)
const error = ref(false)
const start = latestRequest()
let timer
const { el:chartEl, render } = useChart(() => {
  const r = result.value
  if (!r) return {}
  const last = history.value.length
  const values = history.value.map(d => d.ytm)
  const bounds = [r.interval_low, r.interval_high].filter(finite)
  return {
    grid:{left:60,right:34,top:46,bottom:35},
    legend:{top:0}, tooltip:{trigger:'axis',valueFormatter:v => format(Array.isArray(v) ? v.at(-1) : v,4,'%')},
    xAxis:{type:'category',data:[...history.value.map(d => d.trade_date),'+' + r.horizon + '日'],boundaryGap:false,axisLabel:{formatter:d => d.startsWith('+') ? d : d.slice(2),showMaxLabel:true}},
    yAxis:{type:'value',...yieldDomain([...values, r.ytm_pred, ...bounds]),axisLabel:{formatter:v => format(v,3,'%')}},
    series:[
      { type:'line',name:'实际收益率',data:values,showSymbol:false,areaStyle:{opacity:.06} },
      { type:'scatter',name:'预测收益率',data:[[last,r.ytm_pred]],symbolSize:11,
        markLine:{symbol:'none',silent:true,lineStyle:{type:'dashed'},data:bounds.map((yAxis,i) => ({
          yAxis,
          label:{position:i ? 'insideStartTop' : 'insideStartBottom',formatter:format(yAxis,4,'%')},
        }))} },
    ],
  }
}, { immediate:false })

async function predict() {
  clearTimeout(timer)
  const current = start()
  if (!valid.value) return
  busy.value = true
  error.value = false
  try {
    const {data} = await api.predict({...form})
    if (!current()) return
    const end = data.as_of_date
    const daily = await api.curveDaily(data.maturity_code, dateBefore(end,24), end).catch(() => null)
    if (!current()) return
    result.value = data
    history.value = daily?.data || []
    render()
  } catch {
    if (current()) error.value = true
  } finally {
    if (current()) busy.value = false
  }
}
watch(horizons, list => {
  if (!list.includes(form.horizon)) form.horizon = list.find(h => [1,5,10].includes(h))
}, { immediate:true })
watch(form, () => {
  start()
  clearTimeout(timer)
  result.value = null
  busy.value = !!valid.value
  if (valid.value) timer = setTimeout(predict, 180)
}, { immediate:true })
onBeforeUnmount(() => { start(); clearTimeout(timer) })
</script>

<style scoped>
.controls { display:flex; gap:18px; flex-wrap:wrap; align-items:flex-end; margin-bottom:18px }
.filter { min-width:160px; flex:1 }
.filter:nth-child(3) { min-width:230px }
.filter label { font-size:13px; color:var(--muted); display:block; margin-bottom:8px }
.board { grid-template-columns:minmax(340px,1fr) minmax(0,1.8fr) }
.estimate { background:var(--tint); border-radius:12px; padding:20px; font-size:13px; color:var(--deep) }
.estimate strong { display:block; font-size:35px; margin:6px 0 }
dl { display:grid; grid-template-columns:auto 1fr; gap:17px; margin:24px 0 0 }
dt { color:var(--muted) }
dd { text-align:right; margin:0; overflow-wrap:anywhere; font-weight:600 }
@media(max-width:900px) { .board { grid-template-columns:100% } }
</style>
