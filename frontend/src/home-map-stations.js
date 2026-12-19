export const platformElevation = 2.2
export const stationHeight = 1.3
export const stationWidth = 0.62
export const stationDepth = 0.44
export const stationColor = '#7ce5c4'
export const stationBoltColor = '#d5fff1'
export const stationBolt = [[0.05, 0.5], [0.43, 0.5], [0.12, 0.09], [0.47, 0.09], [-0.36, -0.5], [-0.2, -0.08], [-0.49, -0.08]]
export const roadColor = '#477b8c'

export function mapScale(width, height, zoom) {
  return Math.min(width * 0.64, height * 0.81) * zoom / 100
}

export function screenProjection({ width, height, zoom, yaw, tilt }) {
  const scale = mapScale(width, height, zoom)
  const cy = Math.cos(yaw)
  const sy = Math.sin(yaw)
  const st = Math.sin(tilt)
  const ct = Math.cos(tilt)
  return ([x, north], elevation = 0) => [
    width / 2 + (x * cy - north * sy) * scale,
    height * 0.52 - ((x * sy + north * cy) * st + elevation * ct) * scale,
  ]
}

export function stationGroups(stations, options) {
  const { width, height, zoom } = options
  const project = screenProjection(options)
  const cellSize = Math.round(58 - 9 * Math.max(0, zoom - 1))
  const elevation = platformElevation + stationHeight * 0.62
  const groups = new Map()
  for (const station of stations) {
    const [x, y] = project(station.position, elevation)
    if (x < 10 || x > width - 10 || y < 10 || y > height - 10) continue
    const key = `${Math.floor(x / cellSize)}:${Math.floor(y / cellSize)}`
    const group = groups.get(key) ?? { key, x: 0, y: 0, stations: [] }
    group.stations.push(station)
    group.x += x
    group.y += y
    groups.set(key, group)
  }
  return Array.from(groups.values(), group => {
    const count = group.stations.length
    const centerX = group.x / count
    const centerY = group.y / count
    let representative = group.stations[0]
    let distance = Infinity
    for (const station of group.stations) {
      const [x, y] = project(station.position, elevation)
      const offset = (x - centerX) ** 2 + (y - centerY) ** 2
      if (offset >= distance) continue
      representative = station
      distance = offset
    }
    const [x, y] = project(representative.position, elevation)
    return { ...group, x, y, representative }
  })
}

export function stationMarkers(container, showStations) {
  const buttons = new Map()
  return groups => {
    const stale = new Set(buttons.keys())
    for (const group of groups) {
      let marker = buttons.get(group.key)
      if (!marker) {
        const button = document.createElement('button')
        button.type = 'button'
        button.className = 'home-map-station-marker'
        marker = { button }
        button.addEventListener('click', () => showStations(marker.group.stations))
        container.append(button)
        buttons.set(group.key, marker)
      }
      stale.delete(group.key)
      marker.group = group
      const { button } = marker
      button.style.left = `${group.x}px`
      button.style.top = `${group.y}px`
      const label = group.stations.length === 1 ? group.stations[0].name : `查看附近 ${group.stations.length} 个充电站点`
      button.title = label
      button.setAttribute('aria-label', label)
    }
    for (const key of stale) {
      buttons.get(key).button.remove()
      buttons.delete(key)
    }
  }
}
