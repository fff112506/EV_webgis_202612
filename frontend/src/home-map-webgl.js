import * as THREE from 'three'
import {
  mapScale, platformElevation, roadColor, stationBolt, stationBoltColor, stationColor, stationDepth, stationHeight, stationWidth,
} from './home-map-stations.js'

function shapeFromRings([outline, ...holes]) {
  const points = ring => ring.map(([x, north]) => new THREE.Vector2(x, north))
  const shape = new THREE.Shape(points(outline))
  shape.holes = holes.map(ring => new THREE.Path(points(ring)))
  return shape
}

function stationLayer() {
  const group = new THREE.Group()
  const chassis = new THREE.MeshLambertMaterial({ color: '#3f9b87', emissive: '#17443b' })
  const trim = new THREE.MeshBasicMaterial({ color: stationColor })
  const bolt = new THREE.MeshBasicMaterial({ color: stationBoltColor })
  const boltGeometry = (width, height) => new THREE.ShapeGeometry(new THREE.Shape(
    stationBolt.map(([x, y]) => new THREE.Vector2(x * width, y * height)),
  ))
  const parts = [
    { geometry: () => new THREE.BoxGeometry(stationWidth, stationHeight, stationDepth), offset: [0, stationHeight / 2, 0], material: chassis },
    { geometry: () => new THREE.BoxGeometry(stationWidth * 1.05, 0.08, stationDepth * 1.05), offset: [0, stationHeight, 0], material: chassis },
    { geometry: () => new THREE.BoxGeometry(0.085, 0.36, 0.12), offset: [stationWidth / 2, 0.53, 0.03], material: trim },
    { geometry: () => boltGeometry(0.46, 0.32).rotateX(-Math.PI / 2), offset: [0, stationHeight + 0.043, 0], material: bolt },
  ]
  for (let side = 0; side < 4; side++) {
    const turn = side * Math.PI / 2
    const span = side % 2 ? stationDepth : stationWidth
    const depth = side % 2 ? stationWidth : stationDepth
    parts.push({
      geometry: () => boltGeometry(span * 0.76, 0.59).rotateY(turn),
      offset: [Math.sin(turn) * (depth / 2 + 0.005), stationHeight * 0.62, Math.cos(turn) * (depth / 2 + 0.005)],
      material: bolt,
    })
  }
  let currentCapacity = 0
  const transform = new THREE.Matrix4()
  return {
    group,
    update(stations, stationCapacity) {
      group.visible = Boolean(stations.length)
      if (!stations.length) return
      if (stationCapacity !== currentCapacity) {
        for (const mesh of group.children) {
          mesh.geometry.dispose()
          mesh.dispose()
        }
        group.clear()
        for (const { geometry, material } of parts) {
          const mesh = new THREE.InstancedMesh(geometry(), material, stationCapacity)
          mesh.frustumCulled = false
          group.add(mesh)
        }
        currentCapacity = stationCapacity
      }
      group.children.forEach((mesh, part) => {
        const [dx, dy, dz] = parts[part].offset
        stations.forEach(({ position: [x, north] }, index) => {
          mesh.setMatrixAt(index, transform.makeTranslation(x + dx, platformElevation + dy, -north + dz))
        })
        mesh.count = stations.length
        mesh.instanceMatrix.needsUpdate = true
      })
    },
  }
}

export function webglMap(canvas, { boundary, water }) {
  const context = canvas.getContext('webgl2', { alpha: false, antialias: true })
  if (!context) return null
  const renderer = new THREE.WebGLRenderer({ canvas, context })
  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#071018')
  scene.add(new THREE.HemisphereLight('#b8e9f2', '#162735', 2))
  const sun = new THREE.DirectionalLight('#eefcff', 1.8)
  sun.position.set(-40, 80, 40)
  scene.add(sun)

  const base = new THREE.Group()
  const lakes = new THREE.Group()
  const ground = new THREE.MeshPhongMaterial({ color: '#17445a', shininess: 12 })
  const edge = new THREE.LineBasicMaterial({ color: '#55b6cc' })
  const blue = new THREE.MeshBasicMaterial({ color: '#267991', polygonOffset: true, polygonOffsetFactor: -1 })
  for (const rings of boundary) {
    const form = new THREE.ExtrudeGeometry(shapeFromRings(rings), { depth: platformElevation, bevelEnabled: false })
    const mesh = new THREE.Mesh(form, ground)
    mesh.rotation.x = -Math.PI / 2
    mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(form), edge))
    base.add(mesh)
  }
  for (const rings of water) {
    const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shapeFromRings(rings)), blue)
    mesh.rotation.x = -Math.PI / 2
    mesh.position.y = platformElevation + 0.03
    lakes.add(mesh)
  }
  const grid = new THREE.GridHelper(288, 36, '#183041', '#183041')
  grid.position.y = -1
  const stationModels = stationLayer()
  const roadMesh = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({
    color: roadColor, transparent: true, opacity: 0.48, depthWrite: false,
  }))
  let currentRoads
  scene.add(base, lakes, grid, roadMesh, stationModels.group)

  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 500)
  let lastWidth = 0
  let lastHeight = 0
  let lastRatio = 0
  return ({ width, height, ratio, yaw, tilt, zoom, showBoundary, showWater, stations, stationCapacity, roads, showRoads }) => {
    if (width !== lastWidth || height !== lastHeight || ratio !== lastRatio) {
      renderer.setPixelRatio(ratio)
      renderer.setSize(width, height, false)
      lastWidth = width
      lastHeight = height
      lastRatio = ratio
    }
    const scale = mapScale(width, height, zoom)
    camera.left = -width / (2 * scale)
    camera.right = -camera.left
    camera.top = height * 0.52 / scale
    camera.bottom = -height * 0.48 / scale
    camera.updateProjectionMatrix()
    const distance = 190 * Math.cos(tilt)
    camera.position.set(-Math.sin(yaw) * distance, 190 * Math.sin(tilt), Math.cos(yaw) * distance)
    camera.lookAt(0, 0, 0)
    base.visible = showBoundary
    lakes.visible = showWater
    if (roads !== currentRoads) {
      const elevations = []
      for (const line of roads) {
        for (let index = 1; index < line.length; index++) {
          const [x1, y1] = line[index - 1]
          const [x2, y2] = line[index]
          elevations.push(x1, platformElevation + 0.05, -y1, x2, platformElevation + 0.05, -y2)
        }
      }
      roadMesh.geometry.dispose()
      roadMesh.geometry = new THREE.BufferGeometry()
      roadMesh.geometry.setAttribute('position', new THREE.Float32BufferAttribute(elevations, 3))
      currentRoads = roads
    }
    roadMesh.visible = Boolean(roads.length) && showRoads
    stationModels.update(stations, stationCapacity)
    renderer.render(scene, camera)
  }
}
