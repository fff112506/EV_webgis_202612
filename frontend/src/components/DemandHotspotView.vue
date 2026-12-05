<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { initMap } from '@supermapgis/iclient-ol/mapping/InitMap.js'
import { Tianditu } from '@supermapgis/iclient-ol/mapping/Tianditu.js'
import Feature from 'ol/Feature.js'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import Point from 'ol/geom/Point.js'
import HeatmapLayer from 'ol/layer/Heatmap.js'
import TileLayer from 'ol/layer/Tile.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { get as getProjection } from 'ol/proj.js'
import { Circle as CircleStyle, Fill, Stroke, Style } from 'ol/style.js'

import { analyzeDemandHotspot, getDemandHotspotResult } from '../api/demandHotspot'
import { getChargingStations } from '../api/chargingStation'

const query = new URLSearchParams(window.location.search)
const TIANDITU_KEY = query.get('tdt') || import.meta.env.VITE_TIANDITU_KEY || ''
const RASTER_MAP_SERVICE_URL =
  'http://127.0.0.1:8090/iserver/services/map-EV_Platform-5/rest/maps/EV_hotspot_map'
const DEFAULT_HOTSPOT_DATASET = 'demand_hotspot_result'

const mapContainer = ref(null)
const rasterMapContainer = ref(null)
const analyzing = ref(false)
const loadingResult = ref(false)
const loadingStations = ref(false)
const errorMessage = ref('')
const demandResult = ref(null)
const hotspotMeta = ref(null)
const searchRadius = ref(1000)
const gridResolution = ref(500)
const showRasterPreview = ref(false)

const legendStops = [
  { color: '#e6f3fb', ratio: 0 },
  { color: '#a8d2e8', ratio: 0.2017 },
  { color: '#fff7c7', ratio: 0.3991 },
  { color: '#ffc273', ratio: 0.6009 },
  { color: '#ff7043', ratio: 0.7983 },
  { color: '#d92f34', ratio: 1 },
]

const rasterLegendItems = computed(() => {
  const maxValue = Number(hotspotMeta.value?.max_value || 0)
  return legendStops.map((item) => ({ ...item, value: maxValue * item.ratio }))
})

let mapInstance = null
let rasterMapInstance = null
let rasterMapSource = null
let rasterMapServiceUrl = ''
const chargingStationSource = new VectorSource()
const heatmapSource = new VectorSource()
const hotspotPointSource = new VectorSource()

const chargingStationLayer = new VectorLayer({
  source: chargingStationSource,
  style: new Style({
    image: new CircleStyle({
      radius: 4,
      fill: new Fill({ color: '#2563eb' }),
      stroke: new Stroke({ color: '#ffffff', width: 1.2 }),
    }),
  }),
})
const heatmapLayer = new HeatmapLayer({
  source: heatmapSource,
  blur: 22,
  radius: 18,
  weight: (feature) => feature.get('weight'),
  gradient: ['#4a78b5', '#8db6db', '#f7f4b2', '#fcae6b', '#ef3b2c'],
})
const hotspotPointLayer = new VectorLayer({
  source: hotspotPointSource,
  style: (feature) => {
    const weight = Number(feature.get('weight') || 0)
    const options = getHotspotMarkerOptions(weight)
    return new Style({
      image: new CircleStyle({
        radius: options.radius,
        fill: new Fill({ color: options.fillColor }),
        stroke: new Stroke({ color: '#ffffff', width: options.strokeWeight }),
      }),
    })
  },
})

function getHotspotMarkerOptions(weight) {
  if (weight >= 0.95) return { radius: 8, fillColor: '#dc2626', strokeWeight: 1.6 }
  if (weight >= 0.8) return { radius: 6, fillColor: '#f97316', strokeWeight: 1.4 }
  return { radius: 5, fillColor: '#facc15', strokeWeight: 1.2 }
}

function formatHotspotIndex(value) {
  return Math.round(Number(value || 0) * 1000000)
}

function formatDensityValue(value) {
  const numericValue = Number(value || 0)
  return numericValue === 0 ? '0' : numericValue.toFixed(6)
}

function formatLegendTooltip(value) {
  return `Index: ${formatHotspotIndex(value)} | Raw density: ${formatDensityValue(value)}`
}

function initServiceMap() {
  const projection = 'EPSG:4326'
  mapInstance = new Map({
    target: mapContainer.value,
    layers: [
      new TileLayer({
        source: new Tianditu({ layerType: 'vec', key: TIANDITU_KEY, projection }),
      }),
      new TileLayer({
        source: new Tianditu({ layerType: 'cva', key: TIANDITU_KEY, projection }),
      }),
      heatmapLayer,
      chargingStationLayer,
      hotspotPointLayer,
    ],
    view: new View({ center: [114.3055, 30.5928], zoom: 9, projection }),
  })
}

async function initRasterPreviewMap() {
  if (!rasterMapContainer.value) return
  const nextServiceUrl = RASTER_MAP_SERVICE_URL
  if (rasterMapInstance && rasterMapServiceUrl === nextServiceUrl) return

  if (rasterMapInstance) {
    rasterMapInstance.setTarget(undefined)
    rasterMapInstance = null
    rasterMapSource = null
  }

  const result = await initMap(nextServiceUrl, {
    mapOptions: { target: rasterMapContainer.value },
    sourceOptions: { cacheEnabled: false },
    viewOptions: { maxZoom: 18, minZoom: 0 },
  })
  rasterMapInstance = result.map
  rasterMapSource = result.layers?.[0]?.getSource?.() || null
  rasterMapServiceUrl = nextServiceUrl
}

function fitRasterPreviewToBounds(bounds) {
  if (!rasterMapInstance || !bounds) return
  const extent = [
    Number(bounds.left),
    Number(bounds.bottom),
    Number(bounds.right),
    Number(bounds.top),
  ]
  if (extent.some((value) => !Number.isFinite(value))) return

  const view = rasterMapInstance.getView()
  const projectionCode = view.getProjection()?.getCode?.() || getProjection('EPSG:4547')?.getCode?.()
  view.fit(extent, {
    size: rasterMapInstance.getSize(),
    padding: [18, 18, 18, 18],
    nearest: false,
    duration: 0,
  })
  if (projectionCode) view.setProjection?.(getProjection(projectionCode))
}

async function loadChargingStations() {
  loadingStations.value = true
  try {
    const response = await getChargingStations()
    const stations = Array.isArray(response.data) ? response.data : []
    chargingStationSource.clear()
    chargingStationSource.addFeatures(stations.map((station) => new Feature({
      geometry: new Point([station.longitude, station.latitude]),
    })))
  } catch (error) {
    errorMessage.value = error.message || 'Failed to load charging stations.'
  } finally {
    loadingStations.value = false
  }
}

async function loadHotspotResult(datasetName) {
  loadingResult.value = true
  try {
    const response = await getDemandHotspotResult({ dataset_name: datasetName })
    hotspotMeta.value = response.data || null
  } catch (error) {
    errorMessage.value = error.message || 'Failed to load hotspot result.'
  } finally {
    loadingResult.value = false
  }
}

function renderHotspotPoints() {
  const points = demandResult.value?.points?.features || []
  const maxScore = Number(demandResult.value?.statistics?.max_score || 1)
  heatmapSource.clear()
  hotspotPointSource.clear()

  points.forEach((item) => {
    const coordinates = item.geometry?.coordinates || []
    if (coordinates.length < 2) return
    const demandScore = Number(item.properties?.demand_score || 0)
    const weight = Math.max(0, Math.min(1, demandScore / maxScore))
    if (weight >= 0.08) {
      heatmapSource.addFeature(new Feature({ geometry: new Point(coordinates), weight }))
    }
    if (weight >= 0.88) {
      hotspotPointSource.addFeature(new Feature({ geometry: new Point(coordinates), weight }))
    }
  })
}

async function showRasterResult() {
  showRasterPreview.value = true
  await nextTick()
  await initRasterPreviewMap()
  rasterMapInstance?.updateSize()
  fitRasterPreviewToBounds(hotspotMeta.value?.bounds)
  rasterMapSource?.refresh()
}

async function runAnalysis() {
  analyzing.value = true
  errorMessage.value = ''
  try {
    const response = await analyzeDemandHotspot({
      method: 'kernel_density',
      search_radius: Number(searchRadius.value),
      grid_resolution: Number(gridResolution.value),
    })
    demandResult.value = response.data || null
    const datasetName = demandResult.value?.hotspot_result?.supermap_result?.dataset?.split('@')[0]
    if (datasetName) await loadHotspotResult(datasetName)
    renderHotspotPoints()
    await showRasterResult()
  } catch (error) {
    errorMessage.value = error.message || 'Demand hotspot analysis failed.'
  } finally {
    analyzing.value = false
  }
}

onMounted(async () => {
  await nextTick()
  initServiceMap()
  await Promise.all([loadChargingStations(), loadHotspotResult(DEFAULT_HOTSPOT_DATASET)])
  await showRasterResult()
})

onBeforeUnmount(() => {
  mapInstance?.setTarget(undefined)
  mapInstance = null
  if (rasterMapInstance) {
    rasterMapInstance.setTarget(undefined)
    rasterMapInstance = null
  }
  rasterMapSource = null
  rasterMapServiceUrl = ''
})
</script>

<template>
  <main class="map-page">
    <section class="control-panel">
      <h1>城市充电需求热力分析</h1>
      <p class="panel-tip">充电需求点、现有充电站与 SuperMap 核密度栅格综合展示。</p>

      <div v-if="errorMessage" class="state-block error-text">{{ errorMessage }}</div>

      <div class="form-block">
        <label class="field-label" for="search-radius">搜索半径（米）</label>
        <input id="search-radius" v-model.number="searchRadius" class="field-input" type="number" min="100" step="100" :disabled="analyzing" />
      </div>

      <div class="form-block">
        <label class="field-label" for="grid-resolution">栅格分辨率（米）</label>
        <input id="grid-resolution" v-model.number="gridResolution" class="field-input" type="number" min="100" step="100" :disabled="analyzing" />
      </div>

      <button class="action-button" type="button" :disabled="analyzing || loadingResult || loadingStations" @click="runAnalysis">
        {{ analyzing ? '正在分析...' : '重新执行热点分析' }}
      </button>

      <section v-if="demandResult" class="summary-panel">
        <h2>需求统计</h2>
        <p>需求点数：{{ demandResult.statistics.count }}</p>
        <p>最高需求得分：{{ demandResult.statistics.max_score }}</p>
        <p>平均需求得分：{{ demandResult.statistics.avg_score }}</p>
        <p>显示方式：热力面与热点核心</p>
      </section>

      <section v-if="hotspotMeta" class="summary-panel">
        <h2>热点栅格结果</h2>
        <p>数据集：{{ hotspotMeta.dataset_name }}@PostGIS_EV</p>
        <p>类型：{{ hotspotMeta.dataset_type }}</p>
        <p>栅格尺寸：{{ hotspotMeta.width }} x {{ hotspotMeta.height }}</p>
        <p>最小值：{{ hotspotMeta.min_value }}</p>
        <p>最大值：{{ hotspotMeta.max_value }}</p>
      </section>
    </section>

    <section class="map-panel">
      <section v-if="showRasterPreview" class="preview-card">
        <header class="preview-card-header">
          <h2>SuperMap 热点栅格</h2>
          <p>EV_hotspot_map 当前发布结果</p>
        </header>
        <div ref="rasterMapContainer" class="preview-map-container"></div>
        <footer class="preview-legend">
          <div class="legend-title">
            充电需求热点指数
            <span class="legend-unit">最大值 x10^6：{{ formatHotspotIndex(hotspotMeta?.max_value) }}</span>
          </div>
          <div class="legend-ramp segmented-ramp">
            <span v-for="item in rasterLegendItems" :key="item.ratio" class="legend-stop" :style="{ left: `${item.ratio * 100}%`, backgroundColor: item.color }" :title="formatLegendTooltip(item.value)"></span>
          </div>
          <div class="legend-labels">
            <span>0</span><span>悬停色标查看原始密度</span><span>{{ formatHotspotIndex(hotspotMeta?.max_value) }}</span>
          </div>
        </footer>
      </section>

      <div ref="mapContainer" class="map-container"></div>
    </section>
  </main>
</template>
