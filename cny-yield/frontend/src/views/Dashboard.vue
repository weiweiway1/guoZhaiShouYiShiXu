<template>
  <MetricStrip :items="metrics" />
  <div v-if="error" class="notice" role="alert">部分行情未能加载。<button class="link-button" @click="load">重试</button></div>
  <div class="board">
    <section class="panel">
      <header class="panel-head"><h2>长短端收益率走势</h2><Periods v-model="months" /></header>
      <div v-if="dates.length" ref="trendEl" class="chart-area" role="img" aria-label="10 年和 3 个月国债收益率历史走势"></div>
      <div v-else class="empty">{{ busy ? '正在加载走势…' : '暂无历史曲线' }}</div>
    </section>
    <section class="panel">
      <header class="panel-head"><h2>到期收益率曲线</h2><RouterLink to="/curve">曲线分析 ↗</RouterLink></header>
      <div v-if="snapshot.length" ref="curveEl" class="chart-area" role="img" aria-label="按剩余期限从短到长排列的最新收益率"></div>
      <div v-else class="empty">暂无曲线快照</div>
    </section>
  </div>
  <section class="panel">
    <header class="panel-head">
      <h2>期限变动排行</h2>
      <span class="text-muted">近 5 个交易日 · 按日均绝对变动排序</span>
    </header>
    <div class="table-wrap" v-if="ranking.length">
      <table class="market-table">
        <thead><tr><th>剩余期限</th><th>最新收益率</th><th>单日变动</th><th>累计变动</th><th>日均绝对变动</th><th>相对幅度</th></tr></thead>
        <tbody>
          <tr v-for="row in ranking" :key="row.maturity_code">
            <td><RouterLink :to="{path:'/predict',query:{term:row.maturity_code}}">{{ store.maturityLabels[row.maturity_code] || row.maturity_code }} ↗</RouterLink></td>
            <td>{{ format(latest[row.maturity_code]?.ytm, 4, '%') }}</td>
            <td :class="tone(latest[row.maturity_code]?.chg_bp)">{{ change(latest[row.maturity_code]?.chg_bp, ' bp') }}</td>
            <td :class="tone(row.cum_bp)">{{ change(row.cum_bp, ' bp') }}</td>
            <td>{{ format(row.mean_abs_bp, 2, ' bp') }}</td>
            <td><div class="track"><i :style="{ width: (row.mean_abs_bp / peak * 100) + '%' }" /></div></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-else class="empty">{{ busy ? '正在加载…' : '暂无变动数据' }}</div>
  </section>
</template>

<script setup>
import { computed, ref, onMounted, watch } from 'vue'
import { useAppStore } from '../stores/app'
import { useChart } from '../composables/useChart'
import { change, format, tone, dateBefore, finite } from '../lib/market'
import { alignCurves, orderedSnapshot, bp } from '../lib/curve'
import { accent } from '../lib/theme'
import MetricStrip from '../components/MetricStrip.vue'
import Periods from '../components/Periods.vue'
import api from '../api'

const store = useAppStore()
const end = store.dataMeta?.max_date
const snapshot = orderedSnapshot(store.overview?.latest || [], store.maturities)
const latest = Object.fromEntries(snapshot.map(r => [r.maturity_code, r]))
const ranking = ref([])
const peak = computed(() => Math.max(.01, ...ranking.value.map(r => Number(r.mean_abs_bp) || 0)))
const months = ref(12)
const shapes = ref([])
const daily = ref({})
const busy = ref(false)
const error = ref(false)
const curve = computed(() => alignCurves(daily.value, ['10Y', '3M']))
const dates = computed(() => {
  const start = dateBefore(end, months.value)
  return curve.value.dates.filter(d => d >= start)
})
const metrics = computed(() => {
  const long = (daily.value['10Y'] || []).map(r => r.ytm)
  const delta = bp(long.at(-1), long.at(-21))
  const state = shapes.value.at(-1)?.state_label
  const spread = (a, b) => bp(latest[a]?.ytm, latest[b]?.ytm)
  const trace = key => shapes.value.map(s => s[key]).filter(finite)
  return [
    { label:'10 年期国债收益率', code:'10Y', value:format(latest['10Y']?.ytm, 4), unit:'%', note:'日变动 ' + change(latest['10Y']?.chg_bp, ' bp'), trace:long.filter(finite) },
    { label:'长短端利差', code:'10Y − 1Y', value:format(spread('10Y','1Y')), unit:'bp', note:'10 年期 − 1 年期', trace:trace('spread_10y_1y') },
    { label:'超长端利差', code:'30Y − 3M', value:format(spread('30Y','3M')), unit:'bp', note:'30 年期 − 3 个月', trace:trace('spread_30y_3m') },
    { label:'利率状态', code:'20D', value:({UP:'上行',DOWN:'下行',FLAT:'震荡'})[state] || '—', tone:({UP:'up',DOWN:'down'})[state], note:'近 20 日 ' + change(delta,' bp') },
  ]
})

const yAxis = { type:'value', scale:true, axisLabel:{ formatter: '{value}%' } }
const tooltip = { trigger:'axis', valueFormatter: v => format(v, 4, '%') }
const { el: trendEl, render } = useChart(() => ({
  tooltip, yAxis, grid:{ left:52, right:16, top:45, bottom:30 },
  legend:{ left:0, top:0, icon:'roundRect' },
  xAxis:{ type:'category', data:dates.value, boundaryGap:false, axisLabel:{ formatter:d => d.slice(5) } },
  series:curve.value.lines.map((values, i) => ({
    name:['10 年期','3 个月'][i], type:'line', symbol:'none', data:values.slice(-dates.value.length),
    lineStyle:{ width:2.2 }, areaStyle:{ opacity:i ? .035 : .075 },
  })),
}))
const { el: curveEl } = useChart(() => ({
  tooltip, yAxis, grid:{ left:46, right:15, top:34, bottom:30 },
  xAxis:{ type:'category', data:snapshot.map(r => r.maturity_code), axisLabel:{ fontSize:10 } },
  series:[{ type:'line', name:'到期收益率', data:snapshot.map(r => r.ytm), symbol:'circle', symbolSize:7,
    lineStyle:{ width:2.5 }, itemStyle:{ color:accent, borderColor:'white', borderWidth:1.5 },
    label:{ show:true, position:'top', color:accent, fontSize:10, formatter:p => format(p.value) },
    labelLayout:{ hideOverlap:true }, areaStyle:{ opacity:.085 },
  }],
}))
watch(months, render)
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = false
  const from = dateBefore(end, 12)
  const [long, short, shape, ranks] = await Promise.allSettled([
    api.curveDaily('10Y', from, end), api.curveDaily('3M', from, end), api.curveShape(from, end), api.ranking(5),
  ])
  error.value = [long, short, shape, ranks].some(r => r.status === 'rejected')
  daily.value = { '10Y':long.value?.data || [], '3M':short.value?.data || [] }
  shapes.value = shape.value?.data || []
  ranking.value = ranks.value?.data || []
  busy.value = false
  render()
}
onMounted(load)
</script>

<style scoped>
.track { width:min(190px,15vw); height:6px; background:var(--tint); margin-left:auto; border-radius:6px }
.track i { display:block; background:var(--accent); height:100%; border-radius:inherit }
</style>
