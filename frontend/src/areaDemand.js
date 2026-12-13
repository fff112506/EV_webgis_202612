import { boundingExtent, getCenter } from 'ol/extent.js'
import { getDistance } from 'ol/sphere.js'

// Grid IDs are projected column_row indices. Use the same blocks in both views.
export function groupAreas(data) {
  const width = Math.max(1, Math.round(3000 / data.parameters.grid_size))
  const blocks = new Map()
  let excluded = 0
  for (const {properties: p, geometry} of data.geojson.features) {
    if (p.status === 'water') continue
    if (!Number.isFinite(p.unmet_demand) || !Number.isFinite(p.demand)) {
      excluded++
      continue
    }
    const id = p.id.split('_').map(i => Math.floor(i / width)).join('·')
    if (!blocks.has(id)) blocks.set(id, {id, cells: [], demand: 0, gap: 0})
    const area = blocks.get(id)
    const points = geometry.coordinates.flat(geometry.type === 'Polygon' ? 1 : 2)
    area.cells.push({id:p.id, center:getCenter(boundingExtent(points)), gap:p.unmet_demand})
    area.demand += p.demand
    area.gap += p.unmet_demand
  }
  return {areas:[...blocks.values()].sort((a,b) => b.gap-a.gap), excluded}
}

// Allocate each station's daily capacity to the nearest outstanding cells first.
export function simulate(areas, sites, radius, capacity) {
  const cells = areas.flatMap(area => area.cells.filter(c => c.gap > 0))
  const remaining = new Map(cells.map(c => [c.id, c.gap]))
  const available = sites.map(() => capacity)
  const pairs = []
  sites.forEach((site, index) => {
    for (const cell of cells) {
      const distance = getDistance(site, cell.center)
      if (distance <= radius) pairs.push({distance, index, id:cell.id})
    }
  })
  pairs.sort((a,b) => a.distance-b.distance)
  for (const {index, id} of pairs) {
    const served = Math.min(available[index], remaining.get(id))
    available[index] -= served
    remaining.set(id, remaining.get(id)-served)
  }
  return areas.map(({id,demand,gap,cells}) => {
    const after = cells.reduce((sum,c) => sum + (remaining.get(c.id) || 0), 0)
    return {id, demand, gap, after, gain:gap-after}
  }).sort((a,b) => b.gain-a.gain || b.after-a.after)
}
