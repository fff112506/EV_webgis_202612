import GeoJSON from 'ol/format/GeoJSON.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Stroke, Style } from 'ol/style.js'

const outline = [
  new Style({ stroke: new Stroke({ color: 'rgba(255, 255, 255, 0.9)', width: 4.5 }) }),
  new Style({ stroke: new Stroke({ color: '#176877', width: 2.5 }) }),
]
const format = new GeoJSON()
let boundaryRequest

function loadBoundary() {
  boundaryRequest ??= fetch('/api/v1/supply-demand/home-map/boundary')
    .then(response => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      return response.json()
    })
    .catch(error => {
      boundaryRequest = undefined
      throw error
    })
  return boundaryRequest
}

export function createWuhanBoundaryLayer(projection = 'EPSG:3857') {
  const source = new VectorSource()
  loadBoundary()
    .then(feature => source.addFeature(format.readFeature(feature, {
      dataProjection: 'EPSG:4326',
      featureProjection: projection,
    })))
    .catch(error => console.warn('武汉市界加载失败', error))
  return new VectorLayer({ source, style: outline })
}
