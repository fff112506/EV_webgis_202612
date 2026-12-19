const metersPerLatitudeDegree = 111195
const palette = [
  [0, 32, 140, 156, 0],
  [0.14, 32, 140, 156, 0.30],
  [0.42, 72, 191, 169, 0.52],
  [0.65, 233, 195, 90, 0.68],
  [0.86, 243, 151, 72, 0.77],
  [1, 214, 83, 66, 0.84],
]

export function buildDemandDensity(points, radius) {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  for (const [longitude, latitude] of points) {
    west = Math.min(west, longitude)
    south = Math.min(south, latitude)
    east = Math.max(east, longitude)
    north = Math.max(north, latitude)
  }

  const metersPerLongitudeDegree = metersPerLatitudeDegree * Math.cos((south + north) * Math.PI / 360)
  const spanX = (east - west) * metersPerLongitudeDegree + 2 * radius
  const spanY = (north - south) * metersPerLatitudeDegree + 2 * radius
  const cellSize = Math.max(radius / 5, Math.max(spanX, spanY) / 1400)
  const stepX = cellSize / metersPerLongitudeDegree
  const stepY = cellSize / metersPerLatitudeDegree
  const width = Math.ceil(spanX / cellSize)
  const height = Math.ceil(spanY / cellSize)
  west -= radius / metersPerLongitudeDegree
  north += radius / metersPerLatitudeDegree

  const density = new Float32Array(width * height)
  const kernelRadius = radius / cellSize
  const radiusSquared = kernelRadius ** 2
  for (const [longitude, latitude, weight] of points) {
    const x = (longitude - west) / stepX - 0.5
    const y = (north - latitude) / stepY - 0.5
    for (let row = Math.max(0, Math.ceil(y - kernelRadius)); row <= Math.min(height - 1, Math.floor(y + kernelRadius)); row++) {
      for (let col = Math.max(0, Math.ceil(x - kernelRadius)); col <= Math.min(width - 1, Math.floor(x + kernelRadius)); col++) {
        const distanceSquared = (col - x) ** 2 + (row - y) ** 2
        if (distanceSquared < radiusSquared) {
          density[row * width + col] += weight * (1 - distanceSquared / radiusSquared) ** 2
        }
      }
    }
  }

  // Ignore near-zero fringe cells and reserve the top end for the densest areas.
  const ranked = density.filter(value => value >= 0.05).sort()
  const reference = Math.max(1, ranked[Math.floor((ranked.length - 1) * 0.985)] || 0)
  const pixels = new Uint8ClampedArray(density.length * 4)
  for (let cell = 0; cell < density.length; cell++) {
    if (density[cell] <= 0) continue
    const intensity = Math.min(1, (density[cell] / reference) ** 0.68)
    const upper = palette.findIndex(stop => stop[0] >= intensity)
    const [low, r0, g0, b0, a0] = palette[upper - 1]
    const [high, r1, g1, b1, a1] = palette[upper]
    const mix = (intensity - low) / (high - low)
    const pixel = cell * 4
    pixels[pixel] = r0 + (r1 - r0) * mix
    pixels[pixel + 1] = g0 + (g1 - g0) * mix
    pixels[pixel + 2] = b0 + (b1 - b0) * mix
    pixels[pixel + 3] = 255 * (a0 + (a1 - a0) * mix)
  }
  return { width, height, pixels, extent: [west, north - height * stepY, west + width * stepX, north] }
}
