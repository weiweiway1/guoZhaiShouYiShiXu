// Portable inference uses only the exported weights. No Python server or external API.
function forward(model, x) {
  const input = x.map((v, i) => Math.min(5, Math.max(-5, (v - model.mu[i]) / model.sd[i])))
  if (input.length !== model.mu.length || !input.every(Number.isFinite)) throw Error('输入特征不完整')
  let sum
  for (const { layers } of model.nets) {
    let a = input
    layers.forEach(({ w, b }, l) => {
      a = w.map((row, i) => {
        let y = b[i]
        for (let k = 0; k < a.length; k++) y += row[k] * a[k]
        return l === layers.length - 1 ? y : Math.tanh(y)
      })
    })
    if (!sum) sum = a
    else a.forEach((v, i) => (sum[i] += v))
  }
  return sum.map((v) => v / model.nets.length)
}

function predict(model, rows, t, index) {
  const { x, scale } = features(rows, t, index)
  const z = forward(model, x)
  return [1, 5, 10].map((h, j) => {
    const limits = z
      .slice(j * 4, j * 4 + 3)
      .sort((a, b) => a - b)
      .map((v) => v * scale * Math.sqrt(h))
    const [lo, mid, hi] = limits.map((v) => rows[t][index] + v / 100)
    return { h, lo, mid, hi, limits, up: 1 / (1 + Math.exp(-z[j * 4 + 3])) }
  })
}
