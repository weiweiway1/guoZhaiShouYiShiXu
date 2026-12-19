import test from 'node:test'
import assert from 'node:assert/strict'
import { alignCurves, bp, orderedSnapshot, yieldDomain } from '../src/lib/curve.js'

test('基点换算与缺失利差', () => {
  assert.ok(Math.abs(bp(2.14, 1.84) - 30) < 1e-9)
  assert.equal(bp(undefined, 1.25), null)
})
test('多期限图按交易日对齐，保留空缺', () => {
  const { dates, lines } = alignCurves({
    '10Y': [{ trade_date:'2020-01-03',ytm:1.4 },{ trade_date:'2020-01-01',ytm:1.2 }],
    '3M': [{ trade_date:'2020-01-02',ytm:1 }],
  }, ['10Y','3M'])
  assert.deepEqual(dates, ['2020-01-01','2020-01-02','2020-01-03'])
  assert.deepEqual(lines, [[1.2,null,1.4],[null,1,null]])
})
test('曲线按到期月数而非代码字典序', () => {
  const rows = [{ maturity_code:'10Y',maturity_months:120 },{ maturity_code:'3M',maturity_months:3 }]
  assert.equal(orderedSnapshot(rows, rows)[0].maturity_code, '3M')
})

test('收益率纵轴覆盖预测区间，过滤缺失点且常数序列有留白', () => {
  const domain = yieldDomain([null, 2.01, '2.04', 1.8, 2.1])
  assert.ok(domain.min < 1.8 && domain.min > 1.7 && domain.max > 2.1)
  const flat = yieldDomain([2, 2])
  assert.ok(flat.min < 2 && flat.max > 2)
  assert.deepEqual(yieldDomain([null, undefined]), {})
})
