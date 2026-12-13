import { canvasMap } from './home-map-canvas.js'
import { roadTrailLayer } from './home-map-road-trails.js'
import { platformElevation, screenProjection, stationGroups, stationMarkers } from './home-map-stations.js'

const home = document.getElementById('home-map')
const view = document.getElementById('home-map-view')
const canvas = document.getElementById('home-map-canvas')
const status = document.getElementById('home-map-status')
const controls = document.getElementById('home-map-controls')
const boundaryCheckbox = document.getElementById('home-map-boundary')
const waterCheckbox = document.getElementById('home-map-water')
const roadsCheckbox = document.getElementById('home-map-roads')
const stationsCheckbox = document.getElementById('home-map-stations')
const stationsStatus = document.getElementById('home-map-stations-status')
const stationName = document.getElementById('home-map-station-name')
const defaultCamera = { yaw: -0.48, tilt: 0.85, zoom: 1 }
const entranceCamera = { yaw: -0.20, tilt: 1.10, zoom: 0.70 }
const camera = { ...defaultCamera }
let started = false

function polygons(geometry) {
  if (geometry.type === 'Polygon') return [geometry.coordinates]
  if (geometry.type === 'MultiPolygon') return geometry.coordinates
  return []
}

function localGeometry(features) {
  const select = kind => features.filter(feature => feature.properties.kind === kind)
    .flatMap(feature => polygons(feature.geometry))
  const boundary = select('city_boundary')
  const water = select('water')
  const points = boundary.flat(2)
  if (!points.length) throw new Error('Missing Wuhan boundary')

  let west = Infinity
  let east = -Infinity
  let south = Infinity
  let north = -Infinity
  for (const [longitude, latitude] of points) {
    west = Math.min(west, longitude)
    east = Math.max(east, longitude)
    south = Math.min(south, latitude)
    north = Math.max(north, latitude)
  }
  const centerLat = (north + south) / 2
  const centerLng = (east + west) / 2
  const longitudeFactor = Math.cos(centerLat * Math.PI / 180)
  const scale = 100 / Math.max((east - west) * longitudeFactor, north - south)
  const project = ([lng, lat]) => [(lng - centerLng) * longitudeFactor * scale, (lat - centerLat) * scale]
  const projectPolygons = items => items.filter(rings => rings.length)
    .map(rings => rings.map(ring => ring.slice(0, -1).map(project)))
  return { boundary: projectPolygons(boundary), water: projectPolygons(water), project }
}

async function loadMapPoints(url, project) {
  const response = await fetch(url, { signal: AbortSignal.timeout(12000) })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const { data } = await response.json()
  return data.filter(station => station.coordinates.every(Number.isFinite))
    .map(station => ({ name: station.name, district: station.district, position: project(station.coordinates) }))
}

async function loadRoads(project) {
  const response = await fetch('/api/v1/supply-demand/home-map/roads', { signal: AbortSignal.timeout(12000) })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const { data } = await response.json()
  if (!data) return []
  const lines = data.type === 'LineString' ? [data.coordinates] : data.coordinates
  return lines.filter(line => line.length > 1).map(line => line.map(project))
}

const districtColors = [
  '#75dbc2', '#38b8d0', '#6a9ee8', '#7391cc', '#9287ca', '#b293ca', '#c4aadd',
  '#a19bd8', '#61b2e5', '#49a3b6', '#4ab49a', '#85c199', '#a6d4b2',
]
const stationNumber = new Intl.NumberFormat('zh-CN')
const stationShare = new Intl.NumberFormat('zh-CN', {
  style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1,
})

function stationDonut(total, districts, activeDistrict) {
  const ring = document.getElementById('home-station-donut')
  const selected = districts.find(([district]) => district === activeDistrict)
  const title = selected ? `${activeDistrict}占全市站点的比例` : `${districts.length} 个区占全市站点的比例`
  const value = selected ? stationShare.format(selected[1].length / total) : stationNumber.format(total)
  const unit = selected ? `${stationNumber.format(selected[1].length)} 个站点` : '全市站点'
  document.getElementById('home-station-share-context').textContent = title
  document.getElementById('home-station-donut-value').textContent = value
  document.getElementById('home-station-donut-unit').textContent = unit
  ring.setAttribute('aria-label', `${title}，${value}，${unit}`)
  let offset = 0
  const stops = districts.map(([district, points, color]) => {
    const start = 100 * offset / total
    offset += points.length
    const end = 100 * offset / total
    const fill = selected && activeDistrict !== district ? `${color}44` : color
    return `${fill} ${start}% ${end}%`
  })
  ring.style.setProperty('--home-donut-fill', `conic-gradient(${stops.join(', ')})`)
}

function districtTable(stations, onSelect) {
  const container = document.getElementById('home-map-district-rows')
  const stats = document.getElementById('home-map-district-stats')
  const byDistrict = new Map()
  for (const station of stations) {
    const district = station.district ?? '区划未标注'
    if (!byDistrict.has(district)) byDistrict.set(district, [])
    byDistrict.get(district).push(station)
  }
  const districts = Array.from(byDistrict).sort((a, b) => b[1].length - a[1].length)
    .map(([district, points], index) => [district, points, districtColors[index % districtColors.length]])
  const rows = [[null, stations], ...districts]
  const buttons = []
  for (const [district, points, color] of rows) {
    const row = container.insertRow()
    const button = document.createElement('button')
    button.type = 'button'
    const swatch = document.createElement('i')
    swatch.setAttribute('aria-hidden', 'true')
    if (color) swatch.style.background = color
    const label = document.createElement('span')
    label.textContent = district ?? '武汉全域'
    button.append(swatch, label)
    button.setAttribute('aria-pressed', String(district === null))
    button.addEventListener('click', () => {
      for (const item of buttons) item.setAttribute('aria-pressed', String(item === button))
      stationDonut(stations.length, districts, district)
      onSelect(points)
    })
    buttons.push(button)
    row.insertCell().append(button)
    row.insertCell().textContent = stationNumber.format(points.length)
    row.insertCell().textContent = district ? stationShare.format(points.length / stations.length) : '100%'
  }
  stats.hidden = !stations.length
  if (stations.length) stationDonut(stations.length, districts, null)
}

function layoutDistricts(labels, groups, options) {
  const project = screenProjection(options)
  for (const { position, element } of labels) {
    const [x, y] = project(position, platformElevation)
    const offset = [-14, 14, -29].find(delta => groups.every(group =>
      Math.abs(group.x - x) > 33 || Math.abs(group.y - y - delta) > 19,
    ))
    element.hidden = !boundaryCheckbox.checked || offset === undefined
      || x < 30 || x > options.width - 30 || y < 35 || y > options.height - 35
    if (element.hidden) continue
    element.style.left = `${x}px`
    element.style.top = `${y + offset}px`
  }
}

function showStationNames(stations) {
  stationName.replaceChildren()
  if (stations.length === 1) {
    stationName.textContent = stations[0].name
  } else {
    const title = document.createElement('strong')
    title.textContent = `附近 ${stations.length} 个充电站点`
    const list = document.createElement('ul')
    for (const station of stations) {
      const item = document.createElement('li')
      item.textContent = station.name
      list.append(item)
    }
    stationName.append(title, list)
  }
  stationName.scrollTop = 0
  stationName.hidden = false
}

async function showMap() {
  const response = await fetch('/api/v1/supply-demand/home-map', { signal: AbortSignal.timeout(12000) })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  const { data } = await response.json()
  const geometry = localGeometry(data.features)
  const renderCanvas = canvasMap(canvas, geometry)
  const updateTrails = roadTrailLayer(document.getElementById('home-map-road-trails'), home)
  const drawMarkers = stationMarkers(document.getElementById('home-map-station-markers'), showStationNames)
  const districtContainer = document.getElementById('home-map-districts')
  let districtLabels = []
  let stations = []
  let activeStations = []
  let roads = []
  let renderActive = renderCanvas
  let queued = false
  let transition
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
  const returnToDefault = (duration, emphasizeIfSettled = false) => {
    if (reducedMotion.matches) {
      transition = undefined
      Object.assign(camera, defaultCamera)
    } else {
      const start = { ...camera }
      const yawDifference = defaultCamera.yaw - start.yaw
      const yaw = Math.atan2(Math.sin(yawDifference), Math.cos(yawDifference))
      const tilt = defaultCamera.tilt - start.tilt
      const zoom = Math.log(defaultCamera.zoom / start.zoom)
      const settled = Math.max(Math.abs(yaw), Math.abs(tilt), Math.abs(zoom)) < 0.001
      transition = { start, yaw, tilt, zoom, duration, startTime: performance.now(), pullBack: emphasizeIfSettled && settled }
    }
    render()
  }
  const advanceCamera = timestamp => {
    if (!transition) return
    const { start, yaw, tilt, zoom, duration, startTime, pullBack } = transition
    const progress = Math.min(1, Math.max(0, (timestamp - startTime) / duration))
    if (progress === 1 || reducedMotion.matches) {
      transition = undefined
      Object.assign(camera, defaultCamera)
      return
    }
    const eased = progress * progress * (3 - 2 * progress)
    const cue = pullBack ? -0.12 * Math.sin(Math.PI * eased) ** 2 : 0
    camera.yaw = start.yaw + yaw * eased
    camera.tilt = start.tilt + tilt * eased
    camera.zoom = start.zoom * Math.exp(zoom * eased + cue)
  }
  const cameraOptions = () => ({
    width: view.clientWidth, height: view.clientHeight, ...camera,
  })
  const render = () => {
    if (queued) return
    queued = true
    requestAnimationFrame(timestamp => {
      queued = false
      advanceCamera(timestamp)
      if (transition) render()
      if (home.hidden || !view.clientWidth || !view.clientHeight) return
      const options = cameraOptions()
      const groups = stationsCheckbox.checked ? stationGroups(activeStations, options) : []
      const layerOptions = {
        ...options,
        ratio: Math.min(window.devicePixelRatio || 1, 1.75),
        showBoundary: boundaryCheckbox.checked, showWater: waterCheckbox.checked,
        stations: groups.map(group => group.representative),
        stationCapacity: stations.length,
        roads, showRoads: roadsCheckbox.checked,
      }
      renderActive(layerOptions)
      updateTrails(layerOptions)
      drawMarkers(groups)
      layoutDistricts(districtLabels, groups, options)
    })
  }

  const clamp = (value, lower, upper) => Math.max(lower, Math.min(upper, value))
  const move = (yaw, tilt) => {
    transition = undefined
    camera.yaw += yaw
    camera.tilt = clamp(camera.tilt + tilt, 0.33, Math.PI / 2 - 0.04)
    render()
  }
  const zoom = factor => {
    transition = undefined
    camera.zoom = clamp(camera.zoom * factor, 0.55, 3)
    render()
  }
  let pointerId
  let pointerStart
  let dragged = false
  view.addEventListener('pointerdown', event => {
    if (event.button !== 0 || pointerId !== undefined || event.target.closest('button')) return
    pointerId = event.pointerId
    pointerStart = [event.clientX, event.clientY]
    dragged = false
    view.setPointerCapture(pointerId)
  })
  view.addEventListener('pointermove', event => {
    if (event.pointerId !== pointerId) return
    dragged ||= Math.hypot(event.clientX - pointerStart[0], event.clientY - pointerStart[1]) > 4
    if (dragged) move(event.movementX * 0.008, event.movementY * 0.006)
  })
  view.addEventListener('pointerup', event => {
    if (event.pointerId === pointerId && !dragged) stationName.hidden = true
  })
  view.addEventListener('lostpointercapture', () => { pointerId = undefined })
  view.addEventListener('wheel', event => {
    event.preventDefault()
    zoom(event.deltaY > 0 ? 0.9 : 1.1)
  }, { passive: false })

  const keys = {
    ArrowLeft: () => move(-0.12, 0), ArrowRight: () => move(0.12, 0),
    ArrowUp: () => move(0, -0.08), ArrowDown: () => move(0, 0.08),
    '+': () => zoom(1.13), '=': () => zoom(1.13), '-': () => zoom(0.88),
  }
  view.addEventListener('keydown', event => {
    if (!Object.hasOwn(keys, event.key)) return
    event.preventDefault()
    keys[event.key]()
  })
  boundaryCheckbox.addEventListener('change', render)
  waterCheckbox.addEventListener('change', render)
  roadsCheckbox.addEventListener('change', render)
  stationsCheckbox.addEventListener('change', () => {
    stationName.hidden = true
    render()
  })
  document.getElementById('home-map-reset').addEventListener('click', () => {
    stationName.hidden = true
    returnToDefault(1450, true)
  })
  new ResizeObserver(render).observe(view)
  view.dataset.renderer = 'canvas'
  controls.hidden = false
  status.hidden = true
  if (!reducedMotion.matches) Object.assign(camera, entranceCamera)
  returnToDefault(1700)

  loadMapPoints('/api/v1/supply-demand/home-map/labels', geometry.project).then(data => {
    districtLabels = data.map(label => {
      const element = document.createElement('span')
      element.className = 'home-map-district-label'
      element.textContent = label.name
      element.hidden = true
      districtContainer.append(element)
      return { ...label, element }
    })
    render()
  }).catch(() => {})

  loadRoads(geometry.project).then(data => {
    roads = data
    roadsCheckbox.disabled = !roads.length
    render()
  }).catch(() => { roadsCheckbox.closest('label').title = '暂时无法读取骨干道路' })

  stationsStatus.hidden = false
  stationsStatus.textContent = '正在读取充电站点…'
  loadMapPoints('/api/v1/charging-stations/home-map', geometry.project).then(data => {
    stations = data
    activeStations = stations
    stationsCheckbox.disabled = !stations.length
    stationsStatus.hidden = Boolean(stations.length)
    if (!stations.length) stationsStatus.textContent = '暂无可展示的充电站点。'
    districtTable(stations, points => {
      transition = undefined
      activeStations = points
      stationsCheckbox.checked = true
      camera.zoom = Math.min(camera.zoom, defaultCamera.zoom)
      stationName.hidden = true
      render()
    })
    render()
  }).catch(() => { stationsStatus.textContent = '暂时无法读取充电站点。' })

  const acceleratedCanvas = document.createElement('canvas')
  acceleratedCanvas.setAttribute('aria-hidden', 'true')
  const fallback = () => {
    acceleratedCanvas.remove()
    renderActive = renderCanvas
    view.dataset.renderer = 'canvas'
    canvas.hidden = false
    render()
  }
  try {
    const { webglMap } = await import('./home-map-webgl.js')
    const renderWebGL = webglMap(acceleratedCanvas, geometry)
    if (!renderWebGL) return
    acceleratedCanvas.addEventListener('webglcontextlost', fallback, { once: true })
    view.append(acceleratedCanvas)
    renderActive = options => {
      try {
        renderWebGL(options)
        canvas.hidden = true
        view.dataset.renderer = 'webgl'
      } catch {
        fallback()
      }
    }
    render()
  } catch {
    fallback()
  }
}

function refreshHome() {
  if (home.hidden || started) return
  started = true
  showMap().catch(() => {
    started = false
    status.textContent = '暂时无法读取武汉边界与水系。'
  })
}

new MutationObserver(refreshHome).observe(home, { attributes: true, attributeFilter: ['hidden'] })
refreshHome()
