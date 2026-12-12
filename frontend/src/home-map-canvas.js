import {
  platformElevation as baseHeight, roadColor, screenProjection, stationBolt, stationBoltColor, stationDepth, stationHeight, stationWidth,
} from './home-map-stations.js'

function polygonPath(context, rings, project, height) {
  context.beginPath()
  for (const ring of rings) {
    context.moveTo(...project(ring[0], height))
    for (let index = 1; index < ring.length; index++) context.lineTo(...project(ring[index], height))
    context.closePath()
  }
}

function drawStations(context, stations, project, { width, height, yaw }) {
  const forward = [Math.sin(yaw), Math.cos(yaw)]
  const depth = ([x, north]) => x * forward[0] + north * forward[1]
  const ordered = [...stations].sort((a, b) => depth(b.position) - depth(a.position))
  for (const { position } of ordered) {
    const [x, y] = project(position, baseHeight)
    if (x < -12 || x > width + 12 || y < -12 || y > height + 12) continue
    const [east, north] = position
    const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([dx, dz]) => [
      east + dx * stationWidth / 2, north + dz * stationDepth / 2,
    ])
    const floor = corners.map(point => project(point, baseHeight))
    const roof = corners.map(point => project(point, baseHeight + stationHeight))
    const sides = corners.map((point, index) => {
      const next = (index + 1) % corners.length
      return { index, next, depth: depth(point) + depth(corners[next]) }
    }).sort((a, b) => b.depth - a.depth)

    const face = (points, color) => {
      context.beginPath()
      context.moveTo(...points[0])
      for (const point of points.slice(1)) context.lineTo(...point)
      context.closePath()
      context.fillStyle = color
      context.fill()
    }
    for (const { index, next } of sides.slice(-2)) {
      face([floor[index], floor[next], roof[next], roof[index]], index % 2 ? '#399d8c' : '#287062')
      const [left, right] = [corners[index], corners[next]]
      face(stationBolt.map(([dx, dy]) => {
        const fraction = 0.5 + dx * 0.76
        const placement = left.map((value, axis) => value + (right[axis] - value) * fraction)
        return project(placement, baseHeight + stationHeight * 0.62 + dy * 0.59)
      }), stationBoltColor)
    }
    face(roof, '#368f7f')
    face(stationBolt.map(([dx, dy]) => project([east + dx * 0.46, north + dy * 0.32], baseHeight + stationHeight)), stationBoltColor)
  }
}

export function canvasMap(canvas, { boundary, water }) {
  const context = canvas.getContext('2d')
  return options => {
    const { width, height, ratio, showBoundary, showWater, stations, roads, showRoads } = options
    const pixelWidth = Math.round(width * ratio)
    const pixelHeight = Math.round(height * ratio)
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth
      canvas.height = pixelHeight
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0)
    context.clearRect(0, 0, width, height)

    const project = screenProjection(options)

    context.beginPath()
    for (let offset = -144; offset <= 144; offset += 8) {
      context.moveTo(...project([offset, -144], -1))
      context.lineTo(...project([offset, 144], -1))
      context.moveTo(...project([-144, offset], -1))
      context.lineTo(...project([144, offset], -1))
    }
    context.strokeStyle = '#183041'
    context.lineWidth = 0.7
    context.stroke()

    const visibleBoundary = showBoundary ? boundary : []
    context.fillStyle = '#1d5770'
    for (const rings of visibleBoundary) {
      for (const ring of rings) {
        context.beginPath()
        for (let index = 0; index < ring.length; index++) {
          const from = ring[index]
          const to = ring[(index + 1) % ring.length]
          context.moveTo(...project(from))
          context.lineTo(...project(to))
          context.lineTo(...project(to, baseHeight))
          context.lineTo(...project(from, baseHeight))
          context.closePath()
        }
        context.fill()
      }
    }
    for (const rings of visibleBoundary) {
      polygonPath(context, rings, project, baseHeight)
      context.fillStyle = '#153c52'
      context.strokeStyle = '#579bb2'
      context.fill('evenodd')
      context.stroke()
    }
    context.fillStyle = '#267991'
    context.beginPath()
    for (const rings of showWater ? water : []) {
      for (const ring of rings) {
        context.moveTo(...project(ring[0], baseHeight))
        for (let index = 1; index < ring.length; index++) context.lineTo(...project(ring[index], baseHeight))
        context.closePath()
      }
    }
    context.fill()
    if (showRoads) {
      context.beginPath()
      for (const line of roads) {
        context.moveTo(...project(line[0], baseHeight + 0.05))
        for (let index = 1; index < line.length; index++) context.lineTo(...project(line[index], baseHeight + 0.05))
      }
      context.strokeStyle = roadColor
      context.globalAlpha = 0.47
      context.lineWidth = 0.8
      context.stroke()
      context.globalAlpha = 1
    }
    drawStations(context, stations, project, options)
  }
}
