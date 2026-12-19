function overview(d) {
  const { item, history: hist } = d
  const vs = hist.map((r) => r[+state.id])
  const base = hist.at(-1)
  const fourth = stat('10年 − 1年', fixed(100 * (base[7] - base[3])) + '<em>bp</em>', '长短端利差')
  const cells =
    stat('到期收益率', show(item.value) + '<em>' + unit() + '</em>', signed(item.daily) + '　较上日') +
    stat('近 5 日变动', signed(item.weekly), '截至 ' + d.date) +
    stat('近 20 日变动', signed(item.monthly), '按有效观测日计算') +
    fourth
  return `<section class="strip">${cells}</section>
    <div class="columns"><div class="stack"><section>
    <div class="between"><h2>收益率走势</h2>${periods()}</div>
    <div class="between legend">${key(accent, item.name + '（' + unit() + '）')}<span>${hist[0][0]}　—　${d.date}</span></div>
    <div id="mainplot" class="chart"></div>
    <div class="foot between"><div>区间高点　<b>${show(Math.max(...vs))}</b>　　 低点　<b>${show(Math.min(...vs))}</b></div>
    ${btn('page:1', '对比曲线' + icon('arrow'), 'link')}</div></section>
    <section class="cta between"><div><h2>历史回放</h2><p>选择起点，先看模型结果，再核对后续走势。</p></div>${btn('example', icon('timer') + ' 进入回放', 'primary')}</section></div>
    <section class="listing"><div class="between"><h2>期限一览</h2>
    <small>8 个期限 · 点选切换</small></div>

    ${tbl(
      [
        '期限',
        '收益率 / %',
        btn(
          'sort',
          '日变动 ' + (state.sort === 'desc' ? '↓' : state.sort === 'asc' ? '↑' : '↕'),
          'bare',
        ),
        '近 20 日',
      ],
      [...d.list]
        .sort((a, b) =>
          state.sort === 'id'
            ? a.id.localeCompare(b.id, undefined, { numeric: true })
            : (a.daily - b.daily) * (state.sort === 'desc' ? -1 : 1),
        )
        .map((r) =>
          row(
            [
              '<b>' + r.name + '</b>' + '',
              show(r.value),
              signed(r.daily),
              mini(r.series, r.monthly > 0 ? colors[2] : r.monthly < 0 ? colors[0] : muted),
            ],
            'class="' +
              (r.id === state.id ? 'current' : '') +
              '" tabindex="0" title="行情日 ' +
              r.date +
              '" data-act="id:' +
              r.id +
              '" data-key="' +
              r.name +
              r.id +
              '"',
          ),
        )
        .join(''),
      'list',
    )}
    <div class="foot">收益率以百分数表示，1 bp 等于 0.01 个百分点。</div></section></div>`
}
function drawOverview(d) {
  const c = +state.id
  const graph = plot(
    'mainplot',
    d.history.map((r) => r[0]),
    [
      line(
        d.item.name,
        d.history.map((r) => r[c]),
        accent,
        { areaStyle: fill(accent), sampling: 'lttb' },
      ),
    ],
  )
  graph.on('click', (e) => {
    if (e.name >= d.first) dispatch('day:' + e.name)
  })
}
function analysis(d) {
  const series = d.history
  const title = '不同日期的期限结构'
  const keys = [key(accent, d.date), key(alt, d.older[0] + ' · ' + state.compare + ' 日前', true)]
  const extra = '<small>各期限按类别等距排列 · 单位为 %</small>'
  const title2 = '期限利差 / bp'
  const compareSelect =
    '<select id="compare" aria-label="对比间隔">' +
    [1, 5, 20, 60]
      .map(
        (k) =>
          '<option value="' +
          k +
          '" ' +
          (state.compare === k ? 'selected' : '') +
          '>对比 ' +
          k +
          ' 日前</option>',
      )
      .join('') +
    '</select>'
  const detail = tbl(
    ['期限', '当前 / %', state.compare + ' 日前 / %', '1 日变动', '5 日变动', '20 日变动'],
    d.list
      .map((r) =>
        row([
          r.name,
          show(r.value),
          show(d.older[+r.id]),
          signed(r.daily),
          signed(r.weekly),
          signed(r.monthly),
        ]),
      )
      .join(''),
  )
  return `<section class="analysis"><div class="between"><h2>${title}</h2>${compareSelect}</div>
    <div class="between legend"><div>${keys.join('')}</div>${extra}</div>
    <div id="detailplot" class="chart"></div>
    <div class="legend between"><span>${title2}　·　${series[0][0]} 至 ${d.date}</span>${segment(
      'spread',
      [
        ['7-3', '10年 − 1年'],
        ['8-1', '30年 − 3个月'],
        ['8-7', '30年 − 10年'],
      ],
      state.spread,
    )}${periods()}</div><div id="volume"></div>
    </section><section><div class="between"><h2>各期限收益率与变动</h2>${btn('export', icon('download') + ' 导出历史数据', 'link')}</div>${detail}</section>`
}
function drawAnalysis(d) {
  const history = d.history,
    days = history.map((r) => r[0])
  {
    const series = [d.history.at(-1), d.older].map((r, j) =>
      line(r[0], r.slice(1), j ? alt : accent, {
        symbol: 'circle',
        showSymbol: true,
        symbolSize: 8,
        lineStyle: { type: j ? 'dashed' : 'solid', width: 2.3 },
        label: {
          show: !j,
          position: 'top',
          formatter: (p) => (innerWidth < 700 ? '' : show(p.value)),
          color: ink,
          backgroundColor: '#ffffffed',
          padding: 3,
        },
      }),
    )
    plot(
      'detailplot',
      d.list.map((s) => s.name),
      series,
      { grid: { left: 10, right: 15, top: 32, bottom: 10, containLabel: true } },
    )
    const [a, b] = state.spread.split('-')
    plot(
      'volume',
      days,
      [
        line(
          '利差',
          history.map((r) => (r[a] - r[b]) * 100),
          accent,
          { areaStyle: fill(accent) },
        ),
      ],
      {
        yAxis: { type: 'value', scale: true, splitNumber: 3, splitLine: { show: false } },
        tooltip: { trigger: 'axis', valueFormatter: (v) => fixed(v) + ' bp' },
      },
    )
  }
}
