function forecast(d, p) {
  const i = p.values.findIndex((v) => v.h === state.h)
  const v = p.values[i],
    realized = p.actual?.[i]
  const cat =
    p.date < '2021'
      ? '训练期 · 仅演示'
      : p.date < '2023'
        ? '验证期 · 仅演示'
        : p.date === d.latest
          ? '最新观测'
          : d.testing
            ? '样本外回放'
            : '窗口回放'
  const info = `<h2>收益率分布</h2><div class="probs">${[
    ['上行', v.up, colors[2]],
    ['持平或下行', 1 - v.up, colors[0]],
  ]
    .map(
      ([t, x, c]) =>
        `<div><b>${t}</b><span class="track"><i style="width:${x * 100}%;background:${c}"></i></span><b>${rate(x)}</b></div>`,
    )
    .join('')}</div>
    <p>方向概率与收益率中位数由不同输出估计，判断可能有差异。</p>
    <div class="pair"><span>当日收益率</span><b>${show(p.base)}%</b></div>
    <div class="pair"><span>区间宽度</span><b>${fixed((v.hi - v.lo) * 100)} bp</b></div>`
  let detail = btn('reveal', icon('check') + ' 核对实际走势', 'primary', !d.next)
  if (p.actual) {
    if (!realized) detail = '<p>后续有效观测不足 ' + v.h + ' 日，暂无对应结果。</p>'
    else {
      const hit = realized.value >= v.lo && realized.value <= v.hi
      detail = `<div class="result"><b>${realized.day}　${show(realized.value)}${unit()}</b>　${signed(change(realized.value, p.base))}<br>
        ${'中位数绝对误差 ' + fixed(Math.abs(v.mid - realized.value) * 100) + ' bp'}　/　${hit ? '落在区间内' : '超出区间'}</div>`
    }
  }
  return `<section class="strip prediction">${stat('未来 ' + v.h + ' 日' + '收益率中位数', show(v.mid) + '<em>%</em>', cat)}
   ${stat('中位变动', signed(change(v.mid, p.base)), '相对预测起点')}
   ${stat('90% 预测区间', show(v.lo) + ' – ' + show(v.hi) + '<em>' + unit() + '</em>', '第 5 至第 95 百分位')}
   <div class="stat"><label>预测步长</label>${horizons()}<small>按有效观测日计算</small></div></section>
   <div class="columns forecast"><section><div class="between"><h2>历史与预测</h2><small>${d.date} 收盘后</small></div>
   <div class="legend">${key(accent, '到期收益率 / %')}${key(alt, '模型中位数', true)}${key('#94aaa9', '90% 区间')}${p.actual ? key('#74529b', '实际值') : ''}</div>
   <div id="projection" class="chart"></div><div class="foot between"><div><b>历史核对</b><p>${d.next ? '预测仅使用当日及之前的行情。' : '当前是最新观测，可切换至历史日期。'}</p></div>${detail}</div></section>
   <section class="distribution">${info}</section></div>
   <section><div class="between"><h2>各步长预测（${unit()}）</h2><div class="controls">${btn('saveResult', icon('download') + ' 导出预测', 'bare')}${btn('batch', icon('rows') + ' 全期限预测', 'outline')}</div></div>
   ${tbl(
     ['步长', '上行概率', '下界', '中位数', '上界', '实际值', '目标日'],
     p.values
       .map((r, j) =>
         row(
           [
             r.h + ' 日',
             rate(r.up),
             show(r.lo),
             show(r.mid),
             show(r.hi),
             p.actual?.[j] ? show(p.actual[j].value) : '—',
             p.actual?.[j]?.day || '—',
           ],
           'class="' + (r.h === v.h ? 'current' : '') + '" tabindex="0" data-act="h:' + r.h + '"',
         ),
       )
       .join(''),
   )}</section>`
}
function drawForecast(d, p) {
  const c = +state.id
  const history = d.history.slice(-30)
  const days = history.map((r) => r[0])
  const N = days.length
  const observed = history.map((r) => r[c])
  const fan = [p.base, p.base, p.base].map((v) =>
    Array(N - 1)
      .fill(null)
      .concat(v),
  )
  const actual = Array(N - 1)
    .fill(null)
    .concat(p.base)
  for (let h = 1; h <= state.h; h++) {
    days.push('+' + h + '日')
    const i = p.values.findIndex((v) => v.h >= h),
      r = p.values[i],
      a = p.values[i - 1] || { lo: p.base, mid: p.base, hi: p.base, h: 0 }
    for (const [j, k] of ['lo', 'mid', 'hi'].entries())
      fan[j].push(a[k] + ((r[k] - a[k]) * (h - a.h)) / (r.h - a.h))
    actual.push(p.future?.[h - 1] ?? null)
  }
  const xMax = N + state.h - 1
  const custom = {
    type: 'custom',
    silent: true,
    data: [[N - 1, p.base]],
    tooltip: { show: false },
    renderItem: (params, api) => {
      const points = []
      for (const j of [0, 2]) {
        const edge = []
        for (let i = N - 1; i < days.length; i++) edge.push(api.coord([i, fan[j][i]]))
        points.push(...(j ? edge.reverse() : edge))
      }
      return { type: 'polygon', shape: { points }, style: { fill: '#acc9c977' } }
    },
  }
  const probe = (arr) => arr.map((v, i) => (i < N - 1 || [0, 1, 5, 10].includes(i - N + 1) ? v : null))
  const items = [
    custom,
    line('历史', observed),
    ...['下界', '中位数', '上界'].map((tag, j) =>
      line(tag, probe(fan[j]), j === 1 ? alt : '#94aaa9', {
        symbol: j === 1 ? 'circle' : 'none',
        showSymbol: j === 1,
        connectNulls: true,
        symbolSize: (v, p) => (p.dataIndex === xMax ? 10 : 5),
        lineStyle: { width: j === 1 ? 2 : 1, type: 'dashed' },
      }),
    ),
  ]
  if (p.actual)
    items.push(
      line('实际', actual, '#74529b', {
        symbol: 'diamond',
        showSymbol: true,
        symbolSize: (v, e) => (e.dataIndex === xMax ? 10 : 4),
        connectNulls: true,
      }),
    )
  plot('projection', days, items, {
    xAxis: {
      type: 'category',
      data: days,
      axisLabel: {
        hideOverlap: true,
        interval: (i) => (i < N - 1 ? i % 7 === 0 : i === xMax || [0, 5, 10].includes(i - N + 1)),
        formatter: (v) => (v.startsWith('+') ? v : v.slice(5)),
      },
      axisTick: { show: false },
    },
  })
}
function comparison(m) {
  const r = m.metrics.find((v) => v.h === state.h)
  let body
  {
    body = `<div class="columns even"><section><h2>预测误差 · bp</h2>
      <div class="bars">${['MAE', 'RMSE'].map((k) => ['net', 'rw'].map((id) => bar((id === 'net' ? '网络' : '随机游走') + ' · ' + k, r[id + k], Math.max(r.netRMSE, r.rwRMSE), id === 'net')).join('')).join('')}</div>
      <p>随机游走沿用当天的收益率。MAE 看平均偏差的绝对值，RMSE 对较大的误差更敏感。</p></section>
      <section><h2>不同步长的区间覆盖率</h2><div id="matrix"></div><small>虚线为名义覆盖率。覆盖率需要与区间宽度一起解读。</small></section></div>
      <section><div class="between"><h2>90% 预测区间 · ${r.h} 日</h2><small>单位为 bp，综合评分越低越好</small></div>
      ${tbl(
        ['方法', '覆盖率', '平均宽度', '区间评分'],
        [
          ['多尺度网络', 'net'],
          ['近 250 个变动', 'rolling'],
          ['固定训练期分位数', 'historical'],
        ]
          .map(([name, k]) => {
            const v = r.intervals[k]
            return row(
              [name, rate(v.coverage), fixed(v.width), fixed(v.score)],
              k === 'net' ? 'class="current"' : '',
            )
          })
          .join(''),
      )}
      <small>Winkler 评分等于区间宽度加上超出边界距离的 20 倍，兼顾范围大小和漏判程度。</small></section>
      <section><h2>测试结果明细</h2>${tbl(['步长', '网络 MAE', '基线 MAE', '网络 RMSE', '基线 RMSE', '上行占比', '方向准确率'], m.metrics.map((v) => row([v.h + ' 日', ...[v.netMAE, v.rwMAE, v.netRMSE, v.rwRMSE].map((x) => fixed(x, 3)), rate(v.frequency), rate(v.accuracy)], v === r ? 'class="current"' : '')).join(''))}</section>`
  }
  return `<section class="strip">${stat('测试起点', m.counts[2].toLocaleString(), '2023 年起 · 统一窗口')}
    ${stat('平均绝对误差', fixed(r.netMAE, 3) + '<em>bp</em>', '模型中位数')}
    ${stat('区间覆盖率', rate(r.coverage), '名义覆盖率 90%')}<div class="stat"><label>测试步长</label>${horizons()}<small>同批样本横向比较</small></div></section>
    ${body}<p>固定测试快照，按品种与日期计数。训练截至 2020 年，2021—2022 年用于验证。每段按最远目标日剔除越界样本，新增行情不改写测试结果。</p>`
}
function bar(k, v, hi, on) {
  return (
    '<div><b>' +
    k +
    '</b><span class="track"><i style="width:' +
    (v / hi) * 100 +
    '%;background:' +
    (on ? accent : '#afbbc0') +
    '"></i></span><b>' +
    fixed(v, 4) +
    '</b></div>'
  )
}
function drawComparison(m) {
  const chart = echarts.init($('#matrix'), null, { renderer: 'svg' })
  charts.push(chart)
  {
    chart.setOption({
      animation: false,
      grid: { top: 30, bottom: 30, left: 42, right: 12 },
      xAxis: { type: 'category', data: ['1 日', '5 日', '10 日'] },
      yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' } },
      series: [
        {
          type: 'bar',
          barWidth: '36%',
          data: m.metrics.map((v) => v.coverage * 100),
          itemStyle: { color: accent },
          label: { show: true, position: 'top', formatter: (p) => fixed(p.value) + '%' },
          markLine: {
            symbol: 'none',
            label: { show: false },
            lineStyle: { color: alt, width: 2 },
            data: [{ yAxis: 90 }],
          },
        },
      ],
    })
  }
}
