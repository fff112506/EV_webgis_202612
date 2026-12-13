import { platformElevation, screenProjection } from './home-map-stations.js'

function trailTracks(roads) {
  return roads.map(points => {
    let length = 0
    const distances = points.map(([x, y], index) => {
      if (index) length += Math.hypot(x - points[index - 1][0], y - points[index - 1][1])
      return length
    })
    return { points, distances, length }
  }).filter(track => track.length > 2).sort((a, b) => b.length - a.length).slice(0, 20)
}

function positionAt({ points, distances }, distance) {
  const index = distances.findIndex(length => length >= distance)
  if (index <= 0) return { point: points[0], index: 0 }
  const start = points[index - 1]
  const end = points[index]
  const fraction = (distance - distances[index - 1]) / (distances[index] - distances[index - 1])
  return { point: [start[0] + (end[0] - start[0]) * fraction, start[1] + (end[1] - start[1]) * fraction], index }
}

export function roadTrailLayer(canvas, home) {
  const context = canvas.getContext('2d')
  const motion = matchMedia('(prefers-reduced-motion: reduce)')
  const level = platformElevation + 0.06
  let trails = []
  let currentRoads
  let options
  let project
  let frame = 0

  function active() {
    return Boolean(options?.showRoads && trails.length && !motion.matches && !home.hidden && !document.hidden)
  }

  function strokeRange(track, from, to, opacity, width) {
    from = Math.max(0, from)
    to = Math.min(track.length, to)
    if (to <= from) return
    const start = positionAt(track, from)
    const end = positionAt(track, to)
    context.beginPath()
    context.moveTo(...project(start.point, level))
    for (let vertex = start.index; vertex < end.index; vertex++) {
      context.lineTo(...project(track.points[vertex], level))
    }
    context.lineTo(...project(end.point, level))
    context.strokeStyle = `rgba(70, 224, 234, ${opacity})`
    context.lineWidth = width
    context.stroke()
  }

  function paintTrail(track, time, index) {
    const tailLength = Math.min(3.8, track.length * 0.68)
    const glowLength = Math.min(4.9, track.length * 0.64)
    const speed = 3 + (index % 4) * 0.31
    const head = (time * speed + index * 2.71) % (track.length + tailLength + 2.1 + glowLength) - glowLength
    for (let band = 0; band < 5; band++) {
      const shift = band * glowLength / 5
      const next = (band + 1) * glowLength / 5
      const opacity = 0.34 * (1 - band / 5) ** 1.6
      strokeRange(track, head + shift, head + next, opacity, 2.3)
      strokeRange(track, head - tailLength - next, head - tailLength - shift, opacity * 0.38, 2.3)
    }
    const bandWidth = tailLength / 7
    for (let band = 0; band < 7; band++) {
      const glow = (band + 1) / 7
      const from = head - tailLength + band * bandWidth
      strokeRange(track, from, from + bandWidth, 0.08 + 0.84 * glow ** 2, 1.05 + glow * 1.55)
    }
    if (head < 0 || head > track.length) return
    const point = positionAt(track, head).point
    context.beginPath()
    context.arc(...project(point, level), 1.6, 0, Math.PI * 2)
    context.fillStyle = '#b7fff8'
    context.fill()
  }

  function draw(timestamp) {
    frame = 0
    if (!active()) {
      canvas.hidden = true
      return
    }
    const { width, height, ratio } = options
    context.clearRect(0, 0, width, height)
    context.setTransform(ratio, 0, 0, ratio, 0, 0)
    context.lineCap = 'round'
    context.shadowBlur = 5
    context.shadowColor = '#2dbbcf'
    trails.forEach((track, index) => paintTrail(track, timestamp / 1000, index))
    frame = requestAnimationFrame(draw)
  }

  function updatePlayback() {
    if (active()) {
      canvas.hidden = false
      if (!frame) frame = requestAnimationFrame(draw)
    } else {
      if (frame) cancelAnimationFrame(frame)
      frame = 0
      canvas.hidden = true
    }
  }

  motion.addEventListener('change', updatePlayback)
  document.addEventListener('visibilitychange', updatePlayback)

  return next => {
    options = next
    if (next.roads !== currentRoads) {
      trails = trailTracks(next.roads)
      currentRoads = next.roads
    }
    project = screenProjection(next)
    const width = Math.round(next.width * next.ratio)
    const height = Math.round(next.height * next.ratio)
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
    }
    updatePlayback()
  }
}
