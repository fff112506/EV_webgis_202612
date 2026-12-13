import test from 'node:test'
import assert from 'node:assert/strict'
import {groupAreas, simulate} from '../src/areaDemand.js'

const feature = (id, gap) => ({
  properties: {id, demand:20, unmet_demand:gap},
  geometry: {type:'Polygon', coordinates:[[[114,30],[114.01,30],[114,30.01],[114,30]]]}
})
const {areas,excluded} = groupAreas({parameters:{grid_size:1000},geojson:{
  features:[feature('0_0',8),feature('1_0',4),feature('3_0',null)]
}})
test('areas omit unknown gaps and aggregate eligible demand', () => {
  assert.equal(excluded,1)
  assert.equal(areas.length,1)
  assert.equal(areas[0].demand,40)
  assert.equal(areas[0].gap,12)
})
test('overlapping stations respect remaining demand, distance and daily capacity', () => {
  const site = [114,30]
  assert.equal(simulate(areas,[site],2000,7)[0].after,5)
  assert.equal(simulate(areas,[site,site],2000,7)[0].gain,12)
  assert.equal(simulate(areas,[site],100,20)[0].gain,0)
  assert.equal(areas[0].gap,12)
})
