export const scenes = { office: '办公', commercial: '商业', transport: '交通', public: '公共服务' }
export const colors = [
  '#17b6b5',
  '#ff9056',
  '#5487f3',
  '#c475e8',
  '#eca923',
  '#48b86f',
  '#f56489',
  '#5964cb',
]
export const areaKey = (id) => String(id ?? 'unknown')
export const category = (p) => p.keyword || p.poi_type || '未分类'
export const sum = (rows) => rows.reduce((n, r) => n + r.value, 0)
export const rank = (map) =>
  [...map].map(([key, value]) => ({ key, value })).sort((a, b) => b.value - a.value)
const add = (map, key, value) => map.set(key, (map.get(key) || 0) + value)

export function basicStats(raw, area, kind) {
  const districts = new Map(),
    categories = new Map(),
    points = []
  for (const p of raw) {
    const key = category(p),
      id = areaKey(p.district_id)
    if (kind && kind !== key) continue
    add(districts, id, 1)
    if (area && area !== id) continue
    add(categories, key, 1)
    points.push(p)
  }
  return {
    points,
    count: points.length,
    value: points.length,
    denominator: raw.length,
    districts: rank(districts),
    categories: rank(categories),
  }
}

// Precompute two days of multipliers once. Spatial weights stay on the same
// scale across all hours, filters and dates, even when the selected area is empty.
export function prepareAtlas({ meta, cells, counts, crs }) {
  if (crs !== 'EPSG:4326' || !['M0', 'M1', 'M2'].includes(meta.model_type)) throw Error('模型数据格式错误')
  const factors = {}
  const peak = {}
  meta.scenes.forEach((s, i) => {
    factors[s] = meta.dynamic_supported
      ? meta.curves[i].map((hours, d) => hours.map((t) => t * meta.scale[d]))
      : [[1]]
    peak[s] = Math.max(...factors[s].flat())
  })
  const maximums = new Map()
  for (const [x, y, , s, w] of cells) add(maximums, x + ',' + y, w * peak[s])
  let ceiling = 0
  for (const n of maximums.values()) ceiling = Math.max(ceiling, n)
  return { meta, cells, counts, factors, ceiling }
}

export function potentialStats(atlas, area, scene, day, hour) {
  const { meta, cells, counts, factors, ceiling } = atlas
  const districts = new Map(),
    contributions = new Map(),
    heat = new Map()
  const curve = meta.dynamic_supported ? Array(24).fill(0) : null
  const d = meta.dynamic_supported ? day : 0,
    h = meta.dynamic_supported ? hour : 0
  let count = 0
  for (const [id, s, n] of counts)
    if ((!area || area === areaKey(id)) && (!scene || scene === s)) count += n
  for (const s of meta.scenes) contributions.set(s, 0)
  for (const [x, y, id, s, w] of cells) {
    const v = w * factors[s][d][h]
    if (!scene || scene === s) add(districts, areaKey(id), v)
    if (area && area !== areaKey(id)) continue
    add(contributions, s, v)
    if (scene && scene !== s) continue
    const key = x + ',' + y
    if (!heat.has(key)) heat.set(key, { longitude: x, latitude: y, value: 0 })
    heat.get(key).value += v
    if (curve) for (let i = 0; i < 24; i++) curve[i] += w * factors[s][d][i]
  }
  const rows = rank(districts)
  return {
    points: [...heat.values()],
    count,
    value: area ? (districts.get(area) ?? 0) : sum(rows),
    denominator: sum(rows),
    categories: rank(contributions),
    districts: rows,
    curve,
    ceiling,
  }
}
