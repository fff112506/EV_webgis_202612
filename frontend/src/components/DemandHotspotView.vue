<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import Feature from 'ol/Feature.js'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../tianditu.js'
import { createWuhanBoundaryLayer } from '../wuhan-boundary.js'
import { buildDemandDensity } from '../demand-density.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import ImageLayer from 'ol/layer/Image.js'
import ImageStatic from 'ol/source/ImageStatic.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle as CircleStyle, Fill, Stroke, Style } from 'ol/style.js'

import { analyzeDemandHotspot } from '../api/demandHotspot'

const mapContainer = ref(null)
const searchRadius = ref(1000)
const loading = ref(false)
const errorMessage = ref('')
const loaded = ref(false)
const showDemandPoints = ref(false)
const selectedDemand = shallowRef(null)
const features = shallowRef([])
const statistics = ref({ count: 0, weighted_total: 0, max_weight: 0, avg_weight: 0 })

const geoJson = new GeoJSON()
const hotspotPointSource = new VectorSource()
let mapInstance = null

const selectedProperties = computed(() => selectedDemand.value?.getProperties?.() || null)

const pointStyle = new Style({ image: new CircleStyle({
  radius: 3,
  fill: new Fill({ color: '#255763' }),
  stroke: new Stroke({ color: '#fff', width: 1 }),
}) })
const selectedPointStyle = new Style({ image: new CircleStyle({
  radius: 6,
  fill: new Fill({ color: '#123e4c' }),
  stroke: new Stroke({ color: '#fff', width: 2 }),
}) })

const demandLayer = new VectorLayer({
  source: hotspotPointSource,
  visible: false,
  style: feature => feature === selectedDemand.value ? selectedPointStyle : pointStyle,
})

const heatmapLayer = new ImageLayer()
function formatNumber(value, digits = 0) {
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: digits }).format(Number(value) || 0)
}

function createHeatmapSource(points, radius) {
  if (!points.length) return null
  const { width, height, pixels, extent } = buildDemandDensity(points, radius)
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  canvas.getContext('2d').putImageData(new ImageData(pixels, width, height), 0, 0)
  return new ImageStatic({ url: canvas.toDataURL(), imageExtent: extent, projection: 'EPSG:4326' })
}

function clearSelection() {
  selectedDemand.value = null
  hotspotPointSource.changed()
}

function toggleDemandPoints() {
  demandLayer.setVisible(showDemandPoints.value)
  if (!showDemandPoints.value) clearSelection()
}

function selectDemand(feature) {
  selectedDemand.value = feature
  hotspotPointSource.changed()
}

async function loadDemand() {
  const radius = Number(searchRadius.value)
  if (!Number.isFinite(radius) || radius < 100 || radius > 10000) return
  loading.value = true
  errorMessage.value = ''
  clearSelection()

  try {
    const response = await analyzeDemandHotspot({
      method: 'client_heatmap',
      search_radius: radius,
    })
    if (!mapInstance) return
    const payload = response.data || response
    const collection = payload.points || { type: 'FeatureCollection', features: [] }
    const parsed = geoJson.readFeatures(collection, {
      dataProjection: 'EPSG:4326',
      featureProjection: 'EPSG:4326',
    }).filter((feature) => {
      const coordinates = feature.getGeometry()?.getCoordinates() || []
      return coordinates.length >= 2 && coordinates.every(Number.isFinite)
    })

    const points = parsed.map(feature => [
      ...feature.getGeometry().getCoordinates().slice(0, 2),
      Number(feature.get('demand_weight')),
    ]).filter(([, , weight]) => Number.isFinite(weight) && weight > 0)
    heatmapLayer.setSource(createHeatmapSource(points, radius))
    hotspotPointSource.clear(true)
    hotspotPointSource.addFeatures(parsed.filter((feature) => Number(feature.get('demand_weight') || 0) >= 0.88))
    features.value = parsed
    statistics.value = payload.statistics || statistics.value
    loaded.value = true
    if (points.length) {
      mapInstance.getView().fit(heatmapLayer.getSource().getImageExtent(), {
        size: mapInstance.getSize(),
        padding: [72, 72, 72, 72],
        maxZoom: 12,
        duration: 350,
      })
    }
  } catch (error) {
    errorMessage.value = error.message || '需求点加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  mapInstance = new Map({
    target: mapContainer.value,
    layers: [
      ...createTiandituLayers(),
      heatmapLayer,
      createWuhanBoundaryLayer('EPSG:4326'),
      demandLayer,
    ],
    view: new View({
      projection: 'EPSG:4326',
      center: [114.3055, 30.5928],
      zoom: 9,
      minZoom: 7,
      maxZoom: 17,
    }),
  })

  mapInstance.on('singleclick', (event) => {
    const feature = mapInstance.forEachFeatureAtPixel(event.pixel, (item) => item, {
      layerFilter: (layer) => layer === demandLayer,
      hitTolerance: 6,
    })
    if (feature) selectDemand(feature)
    else clearSelection()
  })
  mapInstance.on('pointermove', (event) => {
    if (event.dragging) return
    mapContainer.value.style.cursor = mapInstance.hasFeatureAtPixel(event.pixel, {
      layerFilter: (layer) => layer === demandLayer,
      hitTolerance: 6,
    }) ? 'pointer' : ''
  })
  loadDemand()
})

onBeforeUnmount(() => {
  mapInstance?.setTarget(undefined)
  mapInstance = null
})
</script>

<template>
  <main class="map-page demand-map-page">
    <aside class="control-panel demand-side-panel">
      <div class="demand-title-row">
        <div>
          <span class="demand-kicker">DEMAND / POI INTELLIGENCE</span>
          <h1>需求热力分布</h1>
        </div>
        <span class="data-source-mark">PG</span>
      </div>
      <p class="panel-tip">基于 charging_demand POI 点位渲染需求密度。</p>

      <form class="demand-parameter-form" @submit.prevent="loadDemand">
        <label class="field-label" for="demand-search-radius">热力半径（米）</label>
        <div class="demand-input-row">
          <input
            id="demand-search-radius"
            v-model.number="searchRadius"
            class="field-input"
            type="number"
            min="100"
            max="10000"
            step="100"
            :disabled="loading"
          />
          <button class="action-button" type="submit" :disabled="loading" :aria-label="loading ? '正在分析' : '更新热力图'">
            {{ loading ? '…' : '更新' }}
          </button>
        </div>
      </form>

      <p v-if="errorMessage" class="state-block error-text" role="alert">{{ errorMessage }}</p>
      <p v-else-if="loading" class="demand-state" role="status">正在读取 demand 点并更新热力图…</p>
      <p v-else-if="loaded && !features.length" class="demand-state">没有可用的坐标点。</p>

      <section class="demand-stats" aria-label="需求点统计">
        <div class="demand-stat-row"><span>需求点</span><strong>{{ formatNumber(statistics.count) }}</strong></div>
        <div class="demand-stat-row"><span>加权需求</span><strong>{{ formatNumber(statistics.weighted_total, 1) }}</strong></div>
        <div class="demand-stat-row"><span>平均权重</span><strong>{{ formatNumber(statistics.avg_weight, 2) }}</strong></div>
      </section>

      <section v-if="selectedDemand" class="demand-selected" aria-live="polite">
        <div class="demand-section-heading">
          <h2>需求点详情</h2>
          <button type="button" class="icon-close" title="关闭详情" aria-label="关闭详情" @click="clearSelection">×</button>
        </div>
        <dl>
          <div><dt>关键词</dt><dd>{{ selectedProperties.keyword || '未分类' }}</dd></div>
          <div><dt>POI 类型</dt><dd>{{ selectedProperties.poi_type || '未分类' }}</dd></div>
          <div><dt>所属区</dt><dd>{{ selectedProperties.district || '未标注' }}</dd></div>
          <div><dt>需求权重</dt><dd>{{ formatNumber(selectedProperties.demand_weight, 1) }}</dd></div>
        </dl>
      </section>

      <div class="demand-map-legend" aria-label="热力图图例">
        <span><i class="legend-cool"></i>低密度</span>
        <span><i class="legend-warm"></i>中密度</span>
        <span><i class="legend-hot"></i>高密度</span>
      </div>
      <label class="demand-point-toggle">
        <input v-model="showDemandPoints" type="checkbox" @change="toggleDemandPoints">
        显示高权重 POI
      </label>
      <p class="demand-footnote">颜色表示全市范围内的相对加权密度。POI 按类别赋权，停车场类权重最高。</p>
    </aside>

    <section class="map-panel demand-map-panel" aria-label="需求热力地图">
      <div ref="mapContainer" class="map-container demand-map-container"></div>
      <div class="demand-map-label">武汉市<span>POI 需求点 · 热力密度</span></div>
      <div v-if="loading && !loaded" class="demand-map-loading">正在加载需求点…</div>
    </section>
  </main>
</template>
