'use strict'
// Shared by the training exporter and local inference. Yields are percentages.
function features(rows, t, i) {
  if (t < 60 || t >= rows.length || i < 1 || i > 8) throw RangeError('期限或观测窗口无效')
  const y = rows[t],
    x = []
  const median = (vs) =>
    vs
      .sort((a, b) => a - b)
      .slice(3, 5)
      .reduce((a, b) => a + b) / 2
  const short = 1,
    long = 7
  let sum = 0
  for (let k = 1; k <= 60; k++) {
    sum += ((rows[t - k + 1][i] - rows[t - k][i]) * 100) ** 2
    if ([1, 2, 5, 10, 20, 60].includes(k)) {
      const change = y.slice(1).map((v, j) => ((v - rows[t - k][j + 1]) * 100) / Math.sqrt(k))
      const center = median(change),
        own = change[i - 1]
      x.push(own, center, own - center, change[short - 1], change[long - 1], Math.sqrt(sum / k))
    }
  }
  const scale = Math.sqrt(sum / 60 + 1)
  const date = new Date(y[0] + 'T00:00:00Z')
  const end = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0))
  x.push(
    y[i] - y[short],
    y[long] - y[i],
    y[i] - median(y.slice(1)),
    y[i] - y[Math.max(1, i - 1)],
    y[Math.min(i + 1, 8)] - y[i],
    end.getUTCDate() - date.getUTCDate(),
    date.getUTCMonth() % 3,
    Number(date.getUTCMonth() === 11),
    date.getUTCDay(),
  )
  for (let j = 1; j <= 8; j++) x.push(Number(i === j))
  return { x, scale }
}
if (typeof module !== 'undefined') module.exports = { features }
