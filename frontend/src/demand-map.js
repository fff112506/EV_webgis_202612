import OlMap from 'ol/Map.js'
import View from 'ol/View.js'
import Layer from 'ol/layer/Layer.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { Fill, Stroke, Style } from 'ol/style.js'
import { fromLonLat } from 'ol/proj.js'
import { createEmpty, extendCoordinate, isEmpty } from 'ol/extent.js'
import { createTiandituLayers } from './tianditu'
import { createWuhanBoundaryLayer } from './wuhan-boundary'
import { category, areaKey } from './demand-analysis'

export const ramp = ['#2877ed', '#16c6cb', '#adf080', '#ffce44', '#fa523e']

function palette() {
  const c = document.createElement('canvas')
  c.width = 256
  c.height = 1
  const ctx = c.getContext('2d'),
    g = ctx.createLinearGradient(0, 0, 256, 0)
  ramp.forEach((color, i) => g.addColorStop(i / (ramp.length - 1), color))
  ctx.fillStyle = g
  ctx.fillRect(0, 0, 256, 1)
  return ctx.getImageData(0, 0, 256, 1).data
}

export function demandMap(target, select, warn) {
  const canvas = document.createElement('canvas')
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none'
  const ctx = canvas.getContext('2d', { willReadFrequently: true }),
    lut = palette()
  const dot = document.createElement('canvas')
  dot.width = dot.height = 48
  const brush = dot.getContext('2d')
  const g = brush.createRadialGradient(24, 24, 0, 24, 24, 24)
  g.addColorStop(0, '#000')
  g.addColorStop(1, 'transparent')
  brush.fillStyle = g
  brush.fillRect(0, 0, 48, 48)
  let points = [],
    heat = false,
    hits = [],
    limit = 1
  const coords = new Map()
  function draw(frame) {
    const [w, h] = frame.size
    if (!w || !h) return canvas
    canvas.width = w
    canvas.height = h
    const [a, b, c, d, e, f] = frame.coordinateToPixelTransform
    hits = []
    const radius = Math.min(44, Math.max(12, 700 / frame.viewState.resolution))
    for (const p of points) {
      const x = p.x * a + p.y * c + e,
        y = p.x * b + p.y * d + f
      if (x < -radius || x > w + radius || y < -radius || y > h + radius) continue
      if (heat) {
        if (p.row.value <= 0) continue
        ctx.globalAlpha = Math.sqrt(p.row.value / limit)
        ctx.drawImage(dot, x - radius, y - radius, 2 * radius, 2 * radius)
      } else {
        hits.push({ x, y, row: p.row })
        ctx.beginPath()
        ctx.arc(x, y, frame.viewState.zoom < 11 ? 3 : 5, 0, 2 * Math.PI)
        ctx.fillStyle = p.color
        ctx.fill()
        ctx.strokeStyle = '#ffffffaa'
        ctx.lineWidth = 0.8
        ctx.stroke()
      }
    }
    if (heat && points.length) {
      const img = ctx.getImageData(0, 0, w, h),
        pixels = img.data
      for (let i = 0; i < pixels.length; i += 4) {
        const alpha = pixels[i + 3]
        if (!alpha) continue
        pixels[i] = lut[alpha * 4]
        pixels[i + 1] = lut[alpha * 4 + 1]
        pixels[i + 2] = lut[alpha * 4 + 2]
        pixels[i + 3] = Math.min(235, alpha * 2.4)
      }
      ctx.putImageData(img, 0, 0)
    }
    return canvas
  }
  const layer = new Layer({ render: draw })
  const areas = new VectorSource()
  const normal = new Style({ stroke: new Stroke({ color: '#227f90aa', width: 1 }) })
  const focus = new Style({
    stroke: new Stroke({ color: '#056783', width: 2.5 }),
    fill: new Fill({ color: '#42b7d518' }),
  })
  let active = ''
  const boundaries = new VectorLayer({
    source: areas,
    style: (f) => (active === areaKey(f.get('id')) ? focus : normal),
  })
  const tiles = createTiandituLayers()
  tiles.forEach((l) => l.getSource().once('tileloaderror', warn))
  const view = new View({ center: fromLonLat([114.3, 30.58]), zoom: 10, maxZoom: 19 })
  const map = new OlMap({ target, view, layers: [...tiles, boundaries, createWuhanBoundaryLayer(), layer] })
  map.on('singleclick', ({ pixel }) => {
    let selected = null,
      best = 81
    for (const p of hits) {
      const dist = (p.x - pixel[0]) ** 2 + (p.y - pixel[1]) ** 2
      if (dist <= best) {
        best = dist
        selected = p.row
      }
    }
    select(selected && { row: selected, pixel })
  })
  map.on('movestart', () => select(null))
  function locate(id) {
    active = id
    boundaries.changed()
    const district = areas.getFeatures().find((f) => areaKey(f.get('id')) === id)
    let extent = district?.getGeometry().getExtent() || createEmpty()
    if (!district) for (const p of points) extendCoordinate(extent, [p.x, p.y])
    if (isEmpty(extent)) extent = areas.getExtent()
    if (!isEmpty(extent)) view.fit(extent, { padding: [42, 42, 42, 42], maxZoom: 14, duration: 220 })
  }
  return {
    locate,
    districts(json) {
      areas.clear()
      areas.addFeatures(new GeoJSON().readFeatures(json, { featureProjection: 'EPSG:3857' }))
      boundaries.changed()
    },
    show(rows, color, ceiling) {
      heat = ceiling !== undefined
      limit = ceiling || 1
      points = []
      hits = []
      for (const row of rows) {
        const { longitude: x, latitude: y } = row
        if (!Number.isFinite(x) || !Number.isFinite(y) || x < 113 || x > 116 || y < 29 || y > 32) continue
        const key = x + ',' + y
        if (!coords.has(key)) coords.set(key, fromLonLat([x, y]))
        const [mx, my] = coords.get(key)
        points.push({ x: mx, y: my, row, color: heat ? null : color(category(row)) })
      }
      layer.changed()
      return rows.length - points.length
    },
    dispose() {
      map.setTarget(undefined)
      map.dispose()
    },
  }
}
