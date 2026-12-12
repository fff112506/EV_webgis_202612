<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../tianditu.js'
import { createWuhanBoundaryLayer } from '../wuhan-boundary.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { fromLonLat } from 'ol/proj.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle as CircleStyle, Fill, Stroke, Style } from 'ol/style.js'

import { getDailyStationOrders } from '../api/operations'
import 'ol/ol.css'

defineProps({ embedded: Boolean })
const mapContainer = ref(null)
const orderDate = ref('')
const loadedDate = ref('')
const summary = ref(null)
const loading = ref(false)
const errorMessage = ref('')
const selectedStation = shallowRef(null)
const features = shallowRef([])

const totalOrders = computed(() => summary.value?.total_orders ?? 0)
const peakOrders = computed(() => features.value.reduce(
  (maximum, feature) => Math.max(maximum, Number(feature.get('order_count') || 0)),
  0,
))
const rankedStations = computed(() => [...features.value]
  .sort((a, b) => Number(b.get('order_count') || 0) - Number(a.get('order_count') || 0))
  .slice(0, 10))

const geoJson = new GeoJSON()
const orderSource = new VectorSource()
const selectedStyle = new Style({
  image: new CircleStyle({
    radius: 11,
    fill: new Fill({ color: '#e85d3f' }),
    stroke: new Stroke({ color: '#ffffff', width: 2.5 }),
  }),
})

const orderLayer = new VectorLayer({
  source: orderSource,
  style: (feature) => {
    if (feature === selectedStation.value) return selectedStyle
    const count = Number(feature.get('order_count') || 0)
    const max = Math.max(peakOrders.value, 1)
    const ratio = Math.log1p(count) / Math.log1p(max)
    const color = ratio > 0.78 ? '#df654b' : ratio > 0.48 ? '#e7a94d' : '#2a9d8f'
    return new Style({
      image: new CircleStyle({
        radius: 5 + ratio * 9,
        fill: new Fill({ color: `${color}d9` }),
        stroke: new Stroke({ color: '#ffffff', width: 1.5 }),
      }),
    })
  },
})

let mapInstance = null
let requestController

function formatCount(value) {
  return new Intl.NumberFormat('zh-CN').format(value)
}

function clearSelection() {
  selectedStation.value = null
  orderLayer.changed()
}

function selectStation(feature, locate = false) {
  selectedStation.value = feature
  orderLayer.changed()
  if (locate) {
    const coordinate = feature.getGeometry()?.getCoordinates()
    if (coordinate) {
      mapInstance?.getView().animate({
        center: coordinate,
        zoom: Math.max(mapInstance.getView().getZoom() || 9, 11),
        duration: 300,
      })
    }
  }
}

async function loadOrders() {
  if (loading.value) return
  const requestedDate = orderDate.value
  const controller = new AbortController()
  requestController = controller
  loading.value = true
  errorMessage.value = ''
  clearSelection()
  try {
    const response = await getDailyStationOrders(requestedDate, controller.signal)
    const collection = response.data
    const parsed = geoJson.readFeatures(collection, {
      dataProjection: 'EPSG:4326',
      featureProjection: 'EPSG:3857',
    }).filter((feature) => {
      const coordinates = feature.getGeometry()?.getCoordinates() || []
      return coordinates.length >= 2 && coordinates.every(Number.isFinite)
    })
    features.value = parsed
    orderSource.clear(true)
    orderSource.addFeatures(parsed)
    summary.value = response.summary
    loadedDate.value = response.summary.order_date || ''
    orderDate.value = loadedDate.value
    if (parsed.length) {
      mapInstance?.getView().fit(orderSource.getExtent(), {
        size: mapInstance.getSize(),
        padding: [64, 64, 64, 64],
        maxZoom: 12,
        duration: 350,
      })
    }
  } catch (error) {
    if (!controller.signal.aborted) {
      errorMessage.value = error.message || '订单数据加载失败'
      orderDate.value = loadedDate.value
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  mapInstance = new Map({
    target: mapContainer.value,
    layers: [
      ...createTiandituLayers(),
      createWuhanBoundaryLayer(),
      orderLayer,
    ],
    view: new View({
      center: fromLonLat([114.3055, 30.5928]),
      zoom: 10,
      minZoom: 7,
      maxZoom: 17,
    }),
  })

  mapInstance.on('singleclick', (event) => {
    const feature = mapInstance.forEachFeatureAtPixel(event.pixel, (item) => item, {
      layerFilter: (layer) => layer === orderLayer,
      hitTolerance: 6,
    })
    if (feature) selectStation(feature)
    else clearSelection()
  })
  mapInstance.on('pointermove', (event) => {
    if (event.dragging) return
    mapContainer.value.style.cursor = mapInstance.hasFeatureAtPixel(event.pixel, {
      layerFilter: (layer) => layer === orderLayer,
      hitTolerance: 6,
    }) ? 'pointer' : ''
  })
  loadOrders()
})

onBeforeUnmount(() => {
  requestController?.abort()
  mapInstance?.dispose()
  mapInstance = null
})
</script>

<template>
  <main class="map-page operations-map-page" :class="{ 'orders-standalone': !embedded }">
    <aside class="control-panel operations-side-panel">
      <h1>订单空间分析</h1>
      <p class="panel-tip">按订单开始日期汇总运营站点的日订单量。</p>

      <form class="operations-date-form" @submit.prevent="loadOrders">
        <label class="field-label" for="operations-order-date">统计日期</label>
        <div class="operations-date-row">
          <input
            id="operations-order-date"
            v-model="orderDate"
            class="field-input"
            type="date"
            :min="summary?.first_date || undefined"
            :max="summary?.last_date || undefined"
            :disabled="loading"
          />
          <button class="action-button" type="submit" :disabled="loading || !orderDate" :aria-label="loading ? '正在查询' : '查询日期'">
            {{ loading ? '…' : '查询' }}
          </button>
        </div>
      </form>

      <p v-if="errorMessage" class="state-block error-text" role="alert">{{ errorMessage }}</p>
      <p v-else-if="loading" class="operations-state" role="status">正在读取{{ orderDate ? ' ' + orderDate + ' 的' : '最新日期的' }}站点订单…</p>
      <p v-else-if="summary && !summary.first_date" class="operations-state">暂无历史订单数据。</p>
      <p v-else-if="loadedDate && totalOrders === 0" class="operations-state">{{ loadedDate }} 没有订单记录。</p>

      <section class="operations-stats" aria-label="当日汇总">
        <div class="operations-stat-row"><span>地图站点</span><strong>{{ formatCount(features.length) }}</strong></div>
        <div class="operations-stat-row"><span>当日订单</span><strong>{{ formatCount(totalOrders) }}</strong></div>
        <div class="operations-stat-row"><span>可定位站点最高</span><strong>{{ formatCount(peakOrders) }}</strong></div>
        <div v-if="summary?.unlocated_orders" class="operations-stat-row"><span>无法定位的订单</span><strong>{{ formatCount(summary.unlocated_orders) }}</strong></div>
      </section>

      <section v-if="selectedStation" class="operations-selected" aria-live="polite">
        <div class="operations-section-heading">
          <h2>站点详情</h2>
          <button type="button" class="icon-close" title="关闭详情" aria-label="关闭详情" @click="clearSelection">×</button>
        </div>
        <dl>
          <div><dt>站点名称</dt><dd>{{ selectedStation.get('station_name') || '未命名站点' }}</dd></div>
          <div><dt>站点编号</dt><dd>{{ selectedStation.get('station_id') }}</dd></div>
          <div><dt>统计日期</dt><dd>{{ loadedDate }}</dd></div>
          <div><dt>订单量</dt><dd>{{ formatCount(Number(selectedStation.get('order_count') || 0)) }}</dd></div>
        </dl>
      </section>

      <div class="operations-map-legend" aria-label="订单数量图例">
        <span><i class="legend-low"></i>较少</span>
        <span><i class="legend-mid"></i>中等</span>
        <span><i class="legend-high"></i>较多</span>
      </div>
      <p v-if="summary?.first_date" class="operations-footnote">数据范围 {{ summary.first_date }} 至 {{ summary.last_date }}。按订单开始时间统计。</p>
    </aside>

    <section class="map-panel operations-map-panel" aria-label="武汉充电站日订单地图">
      <div ref="mapContainer" class="map-container operations-map-container"></div>
      <div class="operations-map-label">{{ loadedDate || '武汉市' }}<span>武汉行政区 · 运营站点</span></div>
      <div v-if="loading && !loadedDate" class="operations-map-loading">正在加载地图数据…</div>
    </section>

    <aside class="operations-ranking-panel" aria-label="当日充电站运营排行榜">
      <header class="ranking-header">
        <div>
          <h2>站点订单排行</h2>
        </div>
        <span class="ranking-date">{{ loadedDate || orderDate }}</span>
      </header>
      <p v-if="loading" class="ranking-state">正在更新榜单…</p>
      <p v-else-if="!rankedStations.length" class="ranking-state">暂无当日排行数据</p>
      <ol v-else class="ranking-list">
        <li v-for="(station, index) in rankedStations" :key="station.get('station_id')">
          <button
            type="button"
            class="ranking-item"
            :class="{ selected: selectedStation === station }"
            :aria-pressed="selectedStation === station"
            @click="selectStation(station, true)"
          >
            <span class="ranking-position" :class="{ top: index < 3 }">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="ranking-main">
              <span class="ranking-name">{{ station.get('station_name') || `站点 ${station.get('station_id')}` }}</span>
              <span class="ranking-track"><i :style="{ width: `${Math.max(4, Number(station.get('order_count') || 0) / Math.max(peakOrders, 1) * 100)}%` }"></i></span>
            </span>
            <strong class="ranking-count">{{ formatCount(Number(station.get('order_count') || 0)) }}</strong>
          </button>
        </li>
      </ol>
      <footer class="ranking-footer">按当日订单量列出前 10 名<span>共 {{ formatCount(features.length) }} 个可定位站点</span></footer>
    </aside>
  </main>
</template>
