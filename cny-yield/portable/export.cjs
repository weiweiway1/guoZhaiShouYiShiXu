const { features } = require('./features.js')
const fs = require('fs')
const rows = fs
  .readFileSync('curve.csv', 'utf8')
  .trim()
  .split(/\r?\n/)
  .slice(1)
  .map((s) => {
    const [day, ...values] = s.split(',')
    return [day, ...values.map(Number)]
  })
const samples = []
for (let t = 60; t < rows.length - 10; t++)
  for (let i = 1; i <= 8; i++) {
    const { x, scale } = features(rows, t, i)
    samples.push(t, i, scale, ...x)
  }
fs.writeFileSync(process.argv[2], Buffer.from(new Float64Array(samples).buffer))
