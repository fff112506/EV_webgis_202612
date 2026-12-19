import Feature from 'ol/Feature.js'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import Point from 'ol/geom/Point.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { fromLonLat, toLonLat } from 'ol/proj.js'
import { getDistance } from 'ol/sphere.js'
import { Circle, Fill, RegularShape, Stroke, Style } from 'ol/style.js'
import { createTiandituLayers } from './tianditu.js'
import { createWuhanBoundaryLayer } from './wuhan-boundary.js'

const byId = id => document.getElementById(id)
const duplicateMeters = 10 // Same-site uncertainty only. Never merge or reject by distance.
const palette = { existing: '#6592a6', saved: '#729981', draft: '#c08d76' }
const paper = '#f8faf4'

function marker(color, shape) {
  const options = {
    fill: new Fill({ color }),
    stroke: new Stroke({ color: paper, width: 1.5 }),
  }
  return new Style({
    image: shape === 'circle' ? new Circle({ ...options, radius: 4.5 })
      : new RegularShape({ ...options, points: 4, radius: shape === 'square' ? 8 : 11,
        angle: shape === 'square' ? Math.PI / 4 : 0 }),
  })
}

export function validLocation([lng, lat]) {
  return Number.isFinite(lng) && Number.isFinite(lat) &&
    lng >= 113 && lng <= 116 && lat >= 29 && lat <= 32
}

function locationOf(row) {
  return row.readonly ? row.coordinates : [row.longitude, row.latitude]
}

export function createStationMap(state) {
  const controller = new AbortController()
  const { signal } = controller
  const longitude = byId('input-longitude')
  const latitude = byId('input-latitude')
  const district = byId('input-district')
  const pick = byId('station-pick')
  const locate = byId('station-locate')
  const target = byId('station-map')
  const info = byId('station-map-info')
  const validation = byId('station-validation')
  const panel = byId('station-map-panel')
  const toggle = byId('station-panel-toggle')
  const source = new VectorSource()
  const draft = new VectorSource()
  for (const [kind, color] of Object.entries(palette)) {
    panel.style.setProperty('--station-' + kind, color)
  }
  const existingStyle = marker(palette.existing, 'circle')
  const savedStyle = marker(palette.saved, 'square')
  const facilities = new VectorLayer({
    source, style: f => f.get('record').readonly ? existingStyle : savedStyle,
  })
  const boundary = createWuhanBoundaryLayer()
  boundary.setStyle([
    new Style({ stroke: new Stroke({ color: paper, width: 3 }) }),
    new Style({ stroke: new Stroke({ color: '#647b6d', width: 1.6 }) }),
  ])
  const view = new View({ center: fromLonLat([114.30, 30.60]), zoom: 10, maxZoom: 19 })
  const [base, labels] = createTiandituLayers()
  const water = new VectorSource()
  const waterLayer = new VectorLayer({
    source: water,
    style: new Style({
      fill: new Fill({ color: '#c6dce9' }),
      stroke: new Stroke({ color: '#adc9d9', width: .7 }),
    }),
  })
  const districtLines = new VectorSource()
  const roads = new VectorSource()
  const districtsLayer = new VectorLayer({
    source: districtLines,
    style: new Style({
      fill: new Fill({ color: 'rgba(11, 173, 122, 0.5)' }),
      stroke: new Stroke({ color: '#728875', width: .9 }),
    }),
  })
  const roadLayer = new VectorLayer({
    source: roads,
    style: new Style({ stroke: new Stroke({ color: '#8d8b7a', width: 1.3 }) }),
  })
  const warning = byId('station-map-warning')
  warning.hidden = true
  function showLayerWarning() {
    if (!signal.aborted) warning.hidden = false
  }
  for (const layer of [base, labels]) layer.getSource().once('tileloaderror', showLayerWarning)

  const format = new GeoJSON()
  const projection = { dataProjection: 'EPSG:4326', featureProjection: view.getProjection() }
  const mapSignal = AbortSignal.any([signal, AbortSignal.timeout(15000)])
  async function readMapData(path) {
    const response = await fetch(path, { signal: mapSignal })
    if (!response.ok) throw Error(`HTTP ${response.status}`)
    return (await response.json()).data
  }
  readMapData('/api/v1/supply-demand/home-map').then(data => {
    if (signal.aborted) return
    water.addFeatures(format.readFeatures({
      type: 'FeatureCollection',
      features: data.features.filter(feature => feature.properties.kind === 'water'),
    }, projection))
  }).catch(showLayerWarning)
  readMapData('/api/v1/supply-demand/home-map/roads').then(geometry => {
    if (geometry && !signal.aborted) roads.addFeature(new Feature(format.readGeometry(geometry, projection)))
  }).catch(showLayerWarning)

  const map = new Map({
    target, view,
    layers: [
      base, districtsLayer, roadLayer, waterLayer, labels, boundary, facilities,
      new VectorLayer({ source: draft, style: marker(palette.draft, 'diamond') }),
    ],
  })

  let picking = false
  let districts = []
  let districtError = ''
  let loading = true
  let incomplete = false
  let autoDistrict = ''

  function setPicking(active) {
    picking = active
    pick.setAttribute('aria-pressed', String(active))
    pick.textContent = active ? '结束选点' : '开启选点'
    target.classList.toggle('is-picking', active)
    byId('station-pick-hint').textContent = active
      ? '选点中 · 点击空白位置替换坐标，按 Esc 结束'
      : '浏览中 · 点击站点查看详情'
    info.hidden = true
  }

  function showMap(visible) {
    panel.hidden = !visible
    byId('station-list-panel').hidden = visible
    toggle.textContent = visible ? '站点名录' : '返回地图'
    setPicking(false)
    if (visible) map.updateSize()
  }

  function current() {
    return [longitude.valueAsNumber, latitude.valueAsNumber]
  }

  function check(autoFill = false) {
    const point = current()
    let error = ''
    const warnings = []
    if (!validLocation(point)) {
      error = '请输入有效经纬度（经度 113–116，纬度 29–32）'
    } else {
      const area = districts.find(f => f.getGeometry().intersectsCoordinate(point))
      const name = area?.get('name')
      if (districts.length && !area) error = '当前坐标位于武汉市行政范围外，请重新选点'
      if (districtError) warnings.push(districtError)
      if (name && autoFill && (!district.value || district.value === autoDistrict) &&
          [...district.options].some(option => option.value === name)) {
        district.value = autoDistrict = name
      }
      if (name && district.value && name !== district.value) warnings.push('坐标所属行政区为' + name + '，请核对所选行政区')
      const near = state.records.find(row => {
        const location = locationOf(row)
        return (row.readonly || row.id !== state.editingId) && location &&
          validLocation(location) && getDistance(point, location) <= duplicateMeters
      })
      if (near) warnings.push(`附近 ${duplicateMeters} 米内已有“${near.name}”，请核对是否重复`)
      if (incomplete) warnings.push('部分站点数据未加载，查重不完整')
    }
    validation.textContent = [error, ...warnings].filter(Boolean).join(' · ')
    validation.hidden = !validation.textContent || (!longitude.value && !latitude.value &&
      !longitude.validity.badInput && !latitude.validity.badInput)
    return { error, warnings }
  }

  function sync({ edit = false, recenter = true } = {}) {
    draft.clear()
    info.hidden = true
    const point = current()
    locate.disabled = !validLocation(point)
    if (validLocation(point)) {
      const xy = fromLonLat(point)
      draft.addFeature(new Feature(new Point(xy)))
      if (recenter) view.setCenter(xy)
      if (edit) view.setZoom(16)
    }
    check(!edit)
  }

  function overview() {
    const extent = boundary.getSource().getExtent()
    if (extent.every(Number.isFinite)) {
      view.fit(extent, { padding: [24, 24, 24, 24], maxZoom: 11 })
    } else {
      view.setCenter(fromLonLat([114.30, 30.60]))
      view.setZoom(10)
    }
  }

  map.on('singleclick', event => {
    const rows = map.getFeaturesAtPixel(event.pixel, {
      layerFilter: layer => layer === facilities, hitTolerance: 4,
    }).map(feature => feature.get('record'))
    if (rows.length) {
      info.textContent = rows.map(row => [
        row.name, row.district, row.readonly ? '站点库 · 只读' : '已录入 · ' + row.status,
        locationOf(row).map(n => n.toFixed(6)).join(', '),
      ].join(' · ')).join('\n')
      info.hidden = false
      return
    }
    info.hidden = true
    if (!picking) return
    const [lng, lat] = toLonLat(event.coordinate)
    longitude.value = lng.toFixed(6)
    latitude.value = lat.toFixed(6)
    sync({ recenter: false })
  })

  toggle.addEventListener('click', () => showMap(panel.hidden), { signal })
  pick.addEventListener('click', () => setPicking(!picking), { signal })
  locate.addEventListener('click', () => {
    view.setCenter(fromLonLat(current()))
    view.setZoom(16)
  }, { signal })
  byId('station-overview').addEventListener('click', overview, { signal })
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') setPicking(false)
  }, { signal })
  for (const field of [longitude, latitude]) {
    field.addEventListener('input', () => sync(), { signal })
  }
  district.addEventListener('change', () => { autoDistrict = ''; check() }, { signal })
  showMap(true)

  // Keep polygons in WGS84. The shared city outline is only a MultiLineString.
  fetch('/api/community/districts', { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) })
    .then(async response => {
      if (!response.ok) throw Error()
      const features = format.readFeatures(await response.json()).filter(f =>
        ['Polygon', 'MultiPolygon'].includes(f.getGeometry()?.getType()))
      if (!features.length) throw Error()
      if (!signal.aborted) {
        districts = features
        districtLines.addFeatures(features.map(feature => {
          const copy = feature.clone()
          copy.getGeometry().transform(projection.dataProjection, projection.featureProjection)
          return copy
        }))
      }
    })
    .catch(() => { districtError = '区界不可用，仅完成经纬度范围检查' })
    .finally(() => {
      loading = false
      if (!signal.aborted) check(state.editingId == null)
    })

  return {
    edit() {
      autoDistrict = ''
      showMap(true)
      sync({ edit: true })
    },
    reset() {
      autoDistrict = ''
      setPicking(false)
      draft.clear()
      locate.disabled = true
      validation.hidden = true
    },
    update(recordsIncomplete) {
      incomplete = recordsIncomplete
      info.hidden = true
      source.clear()
      const features = []
      for (const row of state.records) {
        const location = locationOf(row)
        if (location && validLocation(location)) {
          features.push(new Feature({ geometry: new Point(fromLonLat(location)), record: row }))
        }
      }
      source.addFeatures(features)
      check()
    },
    confirmSave() {
      if (loading) return { error: '正在读取行政区范围，请稍后保存' }
      const { error, warnings } = check()
      if (error) return { error }
      return { accepted: !warnings.length || window.confirm(warnings.join('\n') + '\n仍要保存吗？') }
    },
    dispose() {
      controller.abort()
      map.dispose()
      for (const layer of [base, labels]) layer.getSource().dispose()
      for (const vector of [source, draft, districtLines, roads, water]) vector.clear()
    },
  }
}
