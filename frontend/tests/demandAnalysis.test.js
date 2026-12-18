import test from 'node:test'
import assert from 'node:assert/strict'
import { basicStats, prepareAtlas, potentialStats, sum } from '../src/demand-analysis.js'

test('parking remains visible and area share uses all raw points', () => {
  const stats = basicStats(
    [
      { district_id: 1, keyword: '停车场' },
      { district_id: 1, keyword: '医院' },
      { district_id: 2, keyword: '停车场' },
    ],
    '1',
    '停车场',
  )
  assert.equal(stats.count, 1)
  assert.equal(stats.denominator, 3)
  assert.equal(stats.districts.length, 2)
})
test('hourly intensity agrees with cells, area and scene denominators remain distinct', () => {
  const curve = Array(24).fill(0)
  curve[8] = 0.75
  curve[9] = 0.25
  const atlas = prepareAtlas({
    crs: 'EPSG:4326',
    meta: {
      model_type: 'M1',
      dynamic_supported: true,
      scenes: ['office', 'commercial'],
      curves: [
        [curve, curve],
        [curve, curve],
      ],
      scale: [1.2, 0.8],
    },
    cells: [
      [114, 30, 1, 'office', 10],
      [114, 30, 1, 'commercial', 20],
      [115, 30, 2, 'office', 30],
    ],
    counts: [
      [1, 'office', 2],
      [1, 'commercial', 3],
      [2, 'office', 5],
    ],
  })
  const stats = potentialStats(atlas, '1', 'office', 0, 8)
  assert.equal(stats.count, 2)
  assert.equal(stats.value, 9)
  assert.equal(stats.value, stats.curve[8])
  assert.equal(sum(stats.points), stats.value)
  assert.equal(sum(stats.categories), 27)
  assert.equal(stats.denominator, 36)
  const later = potentialStats(atlas, '1', '', 1, 9)
  assert.equal(later.ceiling, stats.ceiling)
  assert.equal(later.points.length, 1)
  assert.equal(later.value, 6)
})
