import { finite } from './market.js'

export const bp = (a, b) => finite(a) && finite(b) ? (a - b) * 100 : null

export function alignCurves(daily, selected) {
  const byCode = selected.map(code => new Map(
    (daily[code] ?? []).map(r => [r.trade_date, finite(r.ytm) ? Number(r.ytm) : null]),
  ))
  const dates = [...new Set(byCode.flatMap(rows => [...rows.keys()]))].sort()
  return { dates, lines: byCode.map(rows => dates.map(d => rows.get(d) ?? null)) }
}

export function orderedSnapshot(rows, maturities) {
  const months = Object.fromEntries(maturities.map(m => [m.maturity_code, m.maturity_months]))
  return [...rows].sort((a, b) => (months[a.maturity_code] ?? Infinity) - (months[b.maturity_code] ?? Infinity))
}

// ECharts 的 markLine 不参与自动缩放，坐标范围应同时容纳历史、预测点和区间。
export function yieldDomain(samples) {
  const numbers = samples.filter(finite).map(Number)
  if (!numbers.length) return {}
  const low = Math.min(...numbers)
  const high = Math.max(...numbers)
  const pad = Math.max((high - low) * .12, .005)
  return { min: Math.floor((low - pad) * 1000) / 1000, max: Math.ceil((high + pad) * 1000) / 1000 }
}
