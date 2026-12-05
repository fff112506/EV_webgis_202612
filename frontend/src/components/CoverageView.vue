<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Tianditu } from '@supermapgis/iclient-ol/mapping/Tianditu.js'
import Feature from 'ol/Feature.js'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import Point from 'ol/geom/Point.js'
import { fromExtent as polygonFromExtent } from 'ol/geom/Polygon.js'
import DragBox from 'ol/interaction/DragBox.js'
import TileLayer from 'ol/layer/Tile.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { shiftKeyOnly } from 'ol/events/condition.js'
import { Circle as CircleStyle, Fill, Stroke, Style } from 'ol/style.js'

import { getAdministrativeRegions } from '../api/administrativeRegion'
import { getChargingStations } from '../api/chargingStation'
import { analyzeCoverage } from '../api/coverageAnalyze'

const query = new URLSearchParams(window.location.search)
const TIANDITU_KEY = query.get('tdt') || import.meta.env.VITE_TIANDITU_KEY || ''

const mapContainer = ref(null)
const loadingStations = ref(false)
const loadingDistricts = ref(false)
const analyzing = ref(false)
const errorMessage = ref('')
const stations = ref([])
const districts = ref([])
const selectionMode = ref('station')
const selectedStationId = ref('')
const selectedDistrict = ref('')
const analysisType = ref('spatial_distance')
const analysisValue = ref(1)
const coverageResult = ref(null)
const selectedBbox = ref(null)
const isDrawingBbox = ref(false)

let mapInstance = null
let dragBox = null
const stationSource = new VectorSource()
const selectedStationSource = new VectorSource()
const coverageSource = new VectorSource()
const bboxSource = new VectorSource()

const stationLayer = new VectorLayer({
  source: stationSource,
  style: new Style({
    image: new CircleStyle({
      radius: 4,
      fill: new Fill({ color: '#2563eb' }),
      stroke: new Stroke({ color: '#ffffff', width: 1.2 }),
    }),
  }),
})
const selectedStationLayer = new VectorLayer({
  source: selectedStationSource,
  style: new Style({
    image: new CircleStyle({
      radius: 7,
      fill: new Fill({ color: '#dc2626' }),
      stroke: new Stroke({ color: '#ffffff', width: 2 }),
    }),
  }),
})
const coverageLayer = new VectorLayer({
  source: coverageSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(249, 115, 22, 0.18)' }),
    stroke: new Stroke({ color: '#f97316', width: 2 }),
  }),
})
const bboxLayer = new VectorLayer({
  source: bboxSource,
  style: new Style({
    fill: new Fill({ color: 'rgba(15, 118, 110, 0.12)' }),
    stroke: new Stroke({ color: '#0f766e', width: 2, lineDash: [8, 6] }),
  }),
})

function initMap() {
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
      coverageLayer,
      bboxLayer,
      stationLayer,
      selectedStationLayer,
    ],
    view: new View({ center: [114.3, 30.6], zoom: 10, projection }),
  })

  dragBox = new DragBox({ condition: shiftKeyOnly })
  dragBox.setActive(false)
  dragBox.on('boxend', () => {
    const extent = dragBox.getGeometry().getExtent()
    selectedBbox.value = {
      xmin: Number(extent[0].toFixed(6)),
      ymin: Number(extent[1].toFixed(6)),
      xmax: Number(extent[2].toFixed(6)),
      ymax: Number(extent[3].toFixed(6)),
    }
    refreshBboxLayer()
    isDrawingBbox.value = false
    dragBox.setActive(false)
  })
  mapInstance.addInteraction(dragBox)
}

function refreshStationLayer() {
  stationSource.clear()
  stationSource.addFeatures(stations.value.map((station) => new Feature({
    geometry: new Point([station.longitude, station.latitude]),
    stationId: station.id,
  })))
}

function refreshSelectedStationLayer() {
  selectedStationSource.clear()
  const station = stations.value.find(
    (item) => String(item.id) === String(selectedStationId.value),
  )
  if (!station) return

  const coordinate = [station.longitude, station.latitude]
  selectedStationSource.addFeature(new Feature({ geometry: new Point(coordinate) }))
  mapInstance?.getView().animate({ center: coordinate, zoom: 13, duration: 500 })
}

function refreshCoverageLayer() {
  coverageSource.clear()
  const coverageGeoJson = coverageResult.value?.map_result?.coverage
  if (!coverageGeoJson) return

  const features = new GeoJSON().readFeatures(coverageGeoJson, {
    dataProjection: 'EPSG:4326',
    featureProjection: 'EPSG:4326',
  })
  coverageSource.addFeatures(features)
}

function refreshBboxLayer() {
  bboxSource.clear()
  if (!selectedBbox.value) return

  const extent = [
    selectedBbox.value.xmin,
    selectedBbox.value.ymin,
    selectedBbox.value.xmax,
    selectedBbox.value.ymax,
  ]
  bboxSource.addFeature(new Feature({ geometry: polygonFromExtent(extent) }))
  mapInstance?.getView().fit(extent, { padding: [40, 40, 40, 40], maxZoom: 13 })
}

function startDrawBbox() {
  if (!dragBox) return
  selectedBbox.value = null
  refreshBboxLayer()
  isDrawingBbox.value = true
  dragBox.setActive(true)
}

function clearBbox() {
  selectedBbox.value = null
  isDrawingBbox.value = false
  dragBox?.setActive(false)
  refreshBboxLayer()
}

function getAnalysisPayload() {
  if (analysisType.value === 'network_time') {
    return { type: 'network_time', value: Number(analysisValue.value), unit: 'minute' }
  }
  if (analysisType.value === 'network_distance') {
    return { type: 'network_distance', value: Number(analysisValue.value), unit: 'kilometer' }
  }
  return { type: 'spatial_distance', value: Number(analysisValue.value), unit: 'kilometer' }
}

function getAnalysisTypeLabel(type) {
  return {
    spatial_distance: '直线距离',
    network_distance: '路网距离',
    network_time: '路网时间',
  }[type] || type
}

async function loadDistricts() {
  loadingDistricts.value = true
  try {
    const response = await getAdministrativeRegions()
    districts.value = Array.isArray(response.data) ? response.data : []
    if (districts.value.length > 0) selectedDistrict.value = districts.value[0].name
  } catch (error) {
    errorMessage.value = error.message || '加载行政区失败。'
  } finally {
    loadingDistricts.value = false
  }
}

async function loadStations() {
  loadingStations.value = true
  errorMessage.value = ''
  try {
    const response = await getChargingStations()
    stations.value = Array.isArray(response.data) ? response.data : []
    if (stations.value.length > 0) selectedStationId.value = String(stations.value[0].id)
    refreshStationLayer()
    refreshSelectedStationLayer()
  } catch (error) {
    errorMessage.value = error.message || '加载充电站失败。'
  } finally {
    loadingStations.value = false
  }
}

async function runAnalysis() {
  analyzing.value = true
  errorMessage.value = ''
  try {
    let selectionPayload
    if (selectionMode.value === 'station') {
      if (!selectedStationId.value) {
        errorMessage.value = '请先选择充电站。'
        return
      }
      selectionPayload = { type: 'station', station_ids: [Number(selectedStationId.value)] }
    } else if (selectionMode.value === 'district') {
      if (!selectedDistrict.value) {
        errorMessage.value = '请先选择行政区。'
        return
      }
      selectionPayload = { type: 'district', district: selectedDistrict.value }
    } else {
      if (!selectedBbox.value) {
        errorMessage.value = '请先在地图上绘制分析范围。'
        return
      }
      selectionPayload = { type: 'bbox', bbox: selectedBbox.value }
    }

    const response = await analyzeCoverage({
      selection: selectionPayload,
      analysis: getAnalysisPayload(),
    })
    coverageResult.value = response.data || null
    refreshCoverageLayer()
    refreshSelectedStationLayer()
  } catch (error) {
    errorMessage.value = error.message || '服务范围分析失败。'
  } finally {
    analyzing.value = false
  }
}

watch(selectedStationId, refreshSelectedStationLayer)
watch(selectionMode, (mode) => {
  errorMessage.value = ''
  isDrawingBbox.value = false
  dragBox?.setActive(false)
  if (mode !== 'bbox') clearBbox()
})
watch(analysisType, (type) => {
  analysisValue.value = type === 'network_time' ? 10 : 1
})

onMounted(async () => {
  await nextTick()
  initMap()
  await loadDistricts()
  await loadStations()
  await runAnalysis()
})

onBeforeUnmount(() => {
  dragBox?.setActive(false)
  mapInstance?.setTarget(undefined)
  mapInstance = null
  dragBox = null
})
</script>

<template>
  <main class="map-page">
    <section class="control-panel">
      <h1>城市充电服务范围分析</h1>
      <p class="panel-tip">武汉市充电设施服务覆盖评估</p>

      <div v-if="errorMessage" class="state-block error-text">{{ errorMessage }}</div>

      <div class="form-block">
        <label class="field-label" for="selection-mode">选择方式</label>
        <select id="selection-mode" v-model="selectionMode" class="field-input" :disabled="analyzing">
          <option value="station">单个充电站</option>
          <option value="district">行政区</option>
          <option value="bbox">绘制范围</option>
        </select>
      </div>

      <div v-if="selectionMode === 'station'" class="form-block">
        <label class="field-label" for="station-select">充电站</label>
        <select id="station-select" v-model="selectedStationId" class="field-input" :disabled="loadingStations || analyzing">
          <option value="" disabled>请选择充电站</option>
          <option v-for="station in stations" :key="station.id" :value="String(station.id)">{{ station.name }}</option>
        </select>
      </div>

      <div v-if="selectionMode === 'district'" class="form-block">
        <label class="field-label" for="district-select">行政区</label>
        <select id="district-select" v-model="selectedDistrict" class="field-input" :disabled="loadingDistricts || analyzing">
          <option value="" disabled>请选择行政区</option>
          <option v-for="district in districts" :key="district.id" :value="district.name">{{ district.name }}</option>
        </select>
      </div>

      <div v-if="selectionMode === 'bbox'" class="form-block">
        <label class="field-label">分析范围</label>
        <button class="action-button" type="button" :disabled="analyzing" @click="startDrawBbox">
          {{ isDrawingBbox ? '正在绘制：按住 Shift 并在地图上拖动' : '绘制分析范围' }}
        </button>
      </div>

      <div v-if="selectionMode === 'bbox' && selectedBbox" class="state-block">
        <p>最小经度：{{ selectedBbox.xmin }}</p>
        <p>最小纬度：{{ selectedBbox.ymin }}</p>
        <p>最大经度：{{ selectedBbox.xmax }}</p>
        <p>最大纬度：{{ selectedBbox.ymax }}</p>
        <button class="action-button" type="button" @click="clearBbox">清除范围</button>
      </div>

      <div class="form-block">
        <label class="field-label" for="analysis-type">分析方式</label>
        <select id="analysis-type" v-model="analysisType" class="field-input" :disabled="analyzing">
          <option value="spatial_distance">直线距离</option>
          <option value="network_distance">路网距离</option>
          <option value="network_time">路网时间</option>
        </select>
      </div>

      <div class="form-block">
        <label class="field-label" for="analysis-value">
          {{ analysisType === 'network_time' ? '服务时间（分钟）' : '服务距离（千米）' }}
        </label>
        <input id="analysis-value" v-model.number="analysisValue" class="field-input" type="number" min="0.1" step="0.1" :disabled="analyzing" />
      </div>

      <button class="action-button" type="button" :disabled="loadingStations || analyzing" @click="runAnalysis">
        {{ analyzing ? '正在分析...' : '执行覆盖分析' }}
      </button>

      <section v-if="coverageResult" class="summary-panel">
        <h2>分析结果</h2>
        <p>分析方式：{{ getAnalysisTypeLabel(coverageResult.sidebar_result.analysis.type) }}</p>
        <p v-if="coverageResult.sidebar_result.analysis.distance_meter !== undefined">服务距离：{{ coverageResult.sidebar_result.analysis.distance_meter }} 米</p>
        <p v-if="coverageResult.sidebar_result.analysis.time_minute !== undefined">服务时间：{{ coverageResult.sidebar_result.analysis.time_minute }} 分钟</p>
        <p>覆盖面积：{{ coverageResult.sidebar_result.coverage_statistics.coverage_area_sq_km }} 平方千米</p>
        <p>充电站数量：{{ coverageResult.sidebar_result.station_count }}</p>
        <ul class="mini-stat-list">
          <li v-for="item in coverageResult.sidebar_result.poi_statistics" :key="item.poi_type">
            <span>{{ item.name }}</span><strong>{{ item.count }}</strong>
          </li>
        </ul>
      </section>
    </section>

    <section class="map-panel">
      <div ref="mapContainer" class="map-container"></div>
    </section>
  </main>
</template>
