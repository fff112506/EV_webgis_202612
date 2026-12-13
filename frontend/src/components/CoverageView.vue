<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Feature from 'ol/Feature.js'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../tianditu.js'
import { createWuhanBoundaryLayer } from '../wuhan-boundary.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import Point from 'ol/geom/Point.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle as CircleStyle, Fill, Stroke, Style } from 'ol/style.js'

import { getAdministrativeRegions } from '../api/administrativeRegion'
import { getChargingStations } from '../api/chargingStation'
import { analyzeCoverage } from '../api/coverageAnalyze'

const mapContainer = ref(null)
const loading = ref(true)
const analyzing = ref(false)
const errorMessage = ref('')
const stations = ref([])
const districts = ref([])
const selectionMode = ref('station')
const selectedStationId = ref('')
const selectedDistrict = ref('')
const analysisType = ref('network_distance')
const analysisValue = ref(1)
const coverageResult = ref(null)
const showCoverage = ref(true)
const showStations = ref(true)
const summary = computed(() => coverageResult.value?.sidebar_result)
const warnings = computed(() => summary.value?.diagnostics?.warnings || [])
const stationSource = new VectorSource()
const selectedSource = new VectorSource()
const coverageSource = new VectorSource()
const format = new GeoJSON()
let mapInstance = null
let disposed = false

const showDemand = ref(true)
const demandSource = new VectorSource()
const demandLayer = new VectorLayer({
  source: demandSource,
  style: new Style({image: new CircleStyle({
    radius: 4, fill: new Fill({color:'#079669'}), stroke: new Stroke({color:'#fff',width:1}),
  })}),
})
watch(showDemand, visible => demandLayer.setVisible(visible))
const stationLayer = new VectorLayer({
  source: stationSource,
  style: new Style({ image: new CircleStyle({
    radius: 4, fill: new Fill({ color: '#2563eb' }),
    stroke: new Stroke({ color: '#ffffff', width: 1 }),
  }) }),
})
const selectedLayer = new VectorLayer({
  source: selectedSource,
  style: new Style({ image: new CircleStyle({
    radius: 6, fill: new Fill({ color: '#dc2626' }),
    stroke: new Stroke({ color: '#ffffff', width: 1.5 }),
  }) }),
})
const coverageLayer = new VectorLayer({
  source: coverageSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(249, 115, 22, 0.26)' }),
    stroke: new Stroke({ color: '#ea580c', width: 1.5 }),
  }),
})

function initMap() {
  mapInstance = new Map({
    target: mapContainer.value,
    layers: [
      ...createTiandituLayers(),
      createWuhanBoundaryLayer('EPSG:4326'),
      coverageLayer, demandLayer, stationLayer, selectedLayer,
    ],
    view: new View({ center: [114.3, 30.6], zoom: 10, projection: 'EPSG:4326' }),
  })
  mapInstance.on('singleclick', (event) => {
    if (selectionMode.value !== 'station' || analyzing.value) return
    const feature = mapInstance.forEachFeatureAtPixel(event.pixel, (item, layer) => (
      layer === stationLayer ? item : undefined
    ), { hitTolerance: 5 })
    if (feature) selectedStationId.value = String(feature.get('stationId'))
  })
}

function stationFeature(station) {
  return new Feature({
    geometry: new Point([station.longitude, station.latitude]), stationId: station.id,
  })
}

function clearResult() {
  coverageResult.value = null
  demandSource.clear()
  coverageSource.clear()
  errorMessage.value = ''
}

function refreshSelection() {
  selectedSource.clear()
  if (selectionMode.value !== 'station') return
  const station = stations.value.find((item) => String(item.id) === selectedStationId.value)
  if (!station) return
  selectedSource.addFeature(stationFeature(station))
  mapInstance?.getView().animate({
    center: [station.longitude, station.latitude], zoom: 13, duration: 300,
  })
}

function readFeatures(collection) {
  return format.readFeatures(collection, {
    dataProjection: 'EPSG:4326', featureProjection: 'EPSG:4326',
  })
}

async function runAnalysis() {
  if (analyzing.value || loading.value) return
  clearResult()
  const value = Number(analysisValue.value)
  const maximum = analysisType.value === 'network_time' ? 120 : 100
  if (!Number.isFinite(value) || value <= 0 || value > maximum) {
    errorMessage.value = `请输入大于 0 且不超过 ${maximum} 的分析阈值。`
    return
  }
  if (selectionMode.value === 'station' && !selectedStationId.value) {
    errorMessage.value = '请先选择充电站。'
    return
  }
  if (selectionMode.value === 'district' && !selectedDistrict.value) {
    errorMessage.value = '请先选择行政区。'
    return
  }
  analyzing.value = true
  try {
    const response = await analyzeCoverage({
      selection: selectionMode.value === 'station'
        ? { type: 'station', station_ids: [Number(selectedStationId.value)] }
        : { type: 'district', district: selectedDistrict.value },
      analysis: {
        type: analysisType.value, value,
        unit: analysisType.value === 'network_time' ? 'minute' : 'kilometer',
      },
    })
    if (disposed) return
    coverageResult.value = response.data
    demandSource.addFeatures((response.data.map_result.demand_coordinates || []).map(point => new Feature(new Point(point))))
    coverageSource.addFeatures(readFeatures(response.data.map_result.coverage))
    selectedSource.clear()
    selectedSource.addFeatures(readFeatures(response.data.map_result.selected_stations))
    const source = coverageSource.isEmpty() ? selectedSource : coverageSource
    if (!source.isEmpty()) {
      mapInstance?.getView().fit(source.getExtent(), {
        padding: [40, 40, 40, 40], maxZoom: 14, duration: 400,
      })
    }
  } catch (error) {
    if (!disposed) errorMessage.value = error.message || '覆盖分析失败。'
  } finally {
    analyzing.value = false
  }
}

watch([selectionMode, selectedStationId, selectedDistrict], () => {
  clearResult()
  refreshSelection()
})
watch(analysisType, (type) => {
  analysisValue.value = type === 'network_time' ? 10 : 1
  clearResult()
})
watch(analysisValue, clearResult)
watch(showCoverage, (visible) => coverageLayer.setVisible(visible))
watch(showStations, (visible) => {
  stationLayer.setVisible(visible)
  selectedLayer.setVisible(visible)
})

onMounted(async () => {
  await nextTick()
  if (disposed) return
  initMap()
  try {
    const [regionsResponse, stationsResponse] = await Promise.all([
      getAdministrativeRegions(), getChargingStations(),
    ])
    if (disposed) return
    districts.value = regionsResponse.data || []
    stations.value = stationsResponse.data || []
    selectedDistrict.value = districts.value[0]?.name || ''
    selectedStationId.value = stations.value.length ? String(stations.value[0].id) : ''
    stationSource.addFeatures(stations.value.map(stationFeature))
    await nextTick()
    loading.value = false
    if (selectedStationId.value) await runAnalysis()
  } catch (error) {
    if (!disposed) errorMessage.value = error.message || '加载分析数据失败。'
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  disposed = true
  mapInstance?.setTarget(undefined)
  mapInstance?.dispose()
  mapInstance = null
})
</script>

<template>
  <main class="map-page coverage-page">
    <section class="control-panel">
      <h1>路网服务可达性</h1>
      <p class="panel-tip">分析充电站服务范围内的需求点</p>
      <p v-if="loading" role="status">正在加载数据...</p>
      <div v-if="errorMessage" class="state-block error-text" role="alert">{{ errorMessage }}</div>

      <div class="form-block">
        <label class="field-label" for="selection-mode">选择方式</label>
        <select id="selection-mode" v-model="selectionMode" class="field-input" :disabled="loading || analyzing">
          <option value="station">单个充电站</option>
          <option value="district">行政区</option>
        </select>
      </div>
      <div v-if="selectionMode === 'station'" class="form-block">
        <label class="field-label" for="station-select">充电站</label>
        <select id="station-select" v-model="selectedStationId" class="field-input" :disabled="loading || analyzing">
          <option value="" disabled>请选择充电站</option>
          <option v-for="station in stations" :key="station.id" :value="String(station.id)">{{ station.name }}</option>
        </select>
      </div>
      <div v-else class="form-block">
        <label class="field-label" for="district-select">行政区</label>
        <select id="district-select" v-model="selectedDistrict" class="field-input" :disabled="loading || analyzing">
          <option value="" disabled>请选择行政区</option>
          <option v-for="district in districts" :key="district.id" :value="district.name">{{ district.name }}</option>
        </select>
      </div>
      <div class="form-block">
        <label class="field-label" for="analysis-type">分析方式</label>
        <select id="analysis-type" v-model="analysisType" class="field-input" :disabled="loading || analyzing">
          <option value="spatial_distance">直线距离</option>
          <option value="network_distance">路网距离</option>
          <option value="network_time">路网时间</option>
        </select>
      </div>
      <div class="form-block">
        <label class="field-label" for="analysis-value">{{ analysisType === 'network_time' ? '服务时间（分钟）' : '服务距离（千米）' }}</label>
        <input id="analysis-value" v-model.number="analysisValue" class="field-input" type="number" min="0.1" :max="analysisType === 'network_time' ? 120 : 100" step="0.1" :disabled="loading || analyzing" />
      </div>
      <button class="action-button" type="button" :disabled="loading || analyzing" @click="runAnalysis">{{ analyzing ? '正在分析...' : '执行覆盖分析' }}</button>

      <section v-if="summary" class="coverage-summary" aria-live="polite">
        <h2>分析结果</h2>
        <dl>
          <div><dt>充电站数量</dt><dd>{{ summary.station_count }}</dd></div>
          <div><dt>范围内需求点</dt><dd>{{ summary.demand_count ?? '—' }} 个</dd></div>
          <div><dt>覆盖面积</dt><dd>{{ summary.coverage_statistics.coverage_area_sq_km }} km²</dd></div>
          <div v-if="summary.analysis.distance_meter !== undefined"><dt>服务距离</dt><dd>{{ summary.analysis.distance_meter }} m</dd></div>
          <div v-if="summary.analysis.time_minute !== undefined"><dt>服务时间</dt><dd>{{ summary.analysis.time_minute }} min</dd></div>
          <div v-if="summary.diagnostics.snapped_station_count !== undefined"><dt>已接入路网站点</dt><dd>{{ summary.diagnostics.snapped_station_count }}</dd></div>
          <div v-if="summary.diagnostics.road_buffer_meter"><dt>道路覆盖半宽</dt><dd>{{ summary.diagnostics.road_buffer_meter }} m</dd></div>
          <div v-if="summary.analysis.time_model"><dt>时间模型</dt><dd>限速静态估算</dd></div>
        </dl>
        <p v-for="warning in warnings" :key="warning" class="coverage-warning">{{ warning }}</p>
        <p v-if="!coverageResult.map_result.coverage.features.length" class="coverage-warning">当前条件下无可达覆盖范围。</p>
      </section>
      <fieldset class="coverage-legend">
        <legend>图层</legend>
        <label><input v-model="showDemand" type="checkbox" /><i class="station-swatch" style="background:#079669"></i>范围内需求点</label>
        <label><input v-model="showCoverage" type="checkbox" /><i class="coverage-swatch"></i>覆盖范围</label>
        <label><input v-model="showStations" type="checkbox" /><i class="station-swatch"></i>充电站</label>
      </fieldset>
    </section>
    <section class="map-panel"><div ref="mapContainer" class="map-container" aria-label="充电站服务覆盖地图"></div></section>
  </main>
</template>

<style scoped>
.coverage-page { height: 100vh; min-height: 0; }
.control-panel { min-width: 0; }
.form-block { margin-top: 15px; }
.coverage-summary { margin-top: 22px; border-top: 1px solid var(--workspace-line); }
.coverage-summary h2 { font-size: 15px; margin: 16px 0 8px; }
.coverage-summary dl { margin: 0; font-size: 12px; }
.coverage-summary dl > div { display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--workspace-line); }
.coverage-summary dt { color: var(--workspace-text-soft); }
.coverage-summary dd { margin: 0; text-align: right; overflow-wrap: anywhere; }
.coverage-warning { color: #e7a04b; font-size: 12px; line-height: 1.6; overflow-wrap: anywhere; }
.coverage-legend { display: grid; gap: 12px; margin: 24px 0 0; padding: 12px 0; border: 0; border-top: 1px solid var(--workspace-line); font-size: 12px; }
.coverage-legend legend { color: var(--workspace-text-soft); }
.coverage-legend label { display: flex; align-items: center; gap: 8px; }
.coverage-legend input { accent-color: #167d89; }
.coverage-swatch { width: 15px; height: 12px; background: rgba(249, 115, 22, 0.26); border: 1px solid #ea580c; }
.station-swatch { width: 9px; height: 9px; border-radius: 50%; background: #2563eb; }
@media (max-width: 900px) {
  .coverage-page { height: 100dvh; overflow-y: auto; grid-template-rows: max-content minmax(60vh, auto); }
  .control-panel { overflow: visible; }
  .map-panel { min-height: 60vh; }
  .map-container { height: 60vh; }
}
</style>
