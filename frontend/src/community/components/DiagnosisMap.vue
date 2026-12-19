<script setup>
import {
  ref,
  computed,
  watch,
  onMounted,
  onBeforeUnmount,
  nextTick
} from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../../tianditu.js'
import { createWuhanBoundaryLayer } from '../../wuhan-boundary.js'
import { createBaseOverlay } from '../base-layer.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import Feature from 'ol/Feature.js'
import Point from 'ol/geom/Point.js'
import { fromLonLat } from 'ol/proj.js'
import { createEmpty, extend, isEmpty } from 'ol/extent.js'
import { Style, Circle as CircleStyle, Fill, Stroke } from 'ol/style.js'
import 'ol/ol.css'
import Draw from 'ol/interaction/Draw.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { toLonLat } from 'ol/proj.js'
import SpatialTools from './SpatialTools.vue'
import { classifyMetric, configs, legendEntries, validMetric } from '../community-map-style.js'


// ========================================
// 1. 组件属性与事件
// ========================================

const props = defineProps({
  scenarioMode: {
    type: Boolean,
    default: false
  },
  dayType: {type: String, default: "weekday"},
  communities: {
    type: Array,
    default: () => []
  },
  facilities: {
    type: Array,
    default: () => []
  },
  workplaces: {
    type: Array,
    default: () => []
  },
  hourlyData: {
    type: Array,
    default: () => []
  },
  activeLayer: {
    type: String,
    default: 'comprehensive_diagnosis_type'
  },
  selectedId: {
    type: [Number, String],
    default: null
  },
  highlight: [String, Number],
  highlightLayer: String,
})

const emit = defineEmits([
  'select-community',
  'select-facility',
  'select-workplace'
])

// ========================================
// 2. 地图实例与状态
// ========================================

const target = ref(null)
const visibleCount = ref(0)

let map = null
let source = null
let layer = null
let observer = null
let draw, analysisSource, analysisLayer
const overlays = {}
const tools = ref(null)
const format = new GeoJSON()
let districtBoundaries

function districtOutlines() {
  const outlines = new VectorSource()
  districtBoundaries ??= fetch('/api/community/districts').then(response => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    return response.json()
  }).catch(error => {
    districtBoundaries = null
    throw error
  })
  districtBoundaries.then(data => outlines.addFeatures(format.readFeatures(data, {
    dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857',
  }))).catch(error => console.warn('行政区边界加载失败', error))
  return new VectorLayer({source: outlines, style: new Style({
    stroke: new Stroke({color: '#3c6a73b3', width: 1.25}),
  })})
}

function clearAnalysis() { if(draw) map?.removeInteraction(draw); draw=null; analysisSource?.clear() }
function startAnalysis(mode) {
  clearAnalysis()
  draw = new Draw({type: mode === 'buffer' || mode === 'query' ? 'Point' : 'Polygon'})
  map.addInteraction(draw)
  draw.once('drawend', e => {
    const geometry = format.writeGeometryObject(e.feature.getGeometry(), {featureProjection:'EPSG:3857',dataProjection:'EPSG:4326'})
    map.removeInteraction(draw); draw=null
    tools.value?.run(geometry)
  })
}
function showResult(result) {
  analysisSource.clear()
  const opts={dataProjection:'EPSG:4326',featureProjection:'EPSG:3857'}
  if(result.area) analysisSource.addFeature(new Feature(format.readGeometry(result.area,opts)))
  for(const collection of [result.features,result.facilities]) if(collection) analysisSource.addFeatures(format.readFeatures(collection,opts))
}


// ========================================
// 3. 图层与配色配置
// ========================================

// ========================================
// 4. 计算属性（当前图层、图例与数据）
// ========================================

const config = computed(() =>
  configs[props.activeLayer] || configs.comprehensive_diagnosis_type
)

const kind = computed(() => {
  if (props.activeLayer === 'public_location_pressure') return 'facility'
  if (props.activeLayer === 'workplace_capacity') return 'workplace'
  return 'community'
})

const legend = computed(() => legendEntries(config.value))
const colorByClass = computed(() => new globalThis.Map(legend.value.map(item => [item.key, item.color])))

const rows = computed(() => {
  if (kind.value === 'facility') {
    return props.facilities
  }

  if (kind.value === 'workplace') {
    return props.workplaces
  }

  if (props.activeLayer.startsWith('hourly_')) {
    const lookup = new globalThis.Map(
      props.hourlyData.map(r => [String(r.community_id), r])
    )
    return props.communities.map(r => ({
      ...r,
      ...(lookup.get(String(r.community_id)) || {})
    }))
  }

  return props.communities
})

// ========================================
// 5. 要素样式与渲染
// ========================================

const styles = new globalThis.Map()

function styleFeature(feature, resolution) {
  const boost = Math.max(0, Math.min(props.scenarioMode ? 3 : 7, Math.round(1.4 * Math.log2(150 / resolution))))
  const row = feature.get('row')
  const c = config.value
  const v = row[c.field || props.activeLayer]

  const classification = classifyMetric(c, v)
  const color = colorByClass.value.get(classification) || '#aeb5bd'

  const selected = (
    kind.value === 'community' &&
    props.selectedId !== null &&
    String(row.community_id) === String(props.selectedId)
  )

  const highlightConfig = configs[props.highlightLayer || props.activeLayer]
  const highlightClass = highlightConfig && classifyMetric(highlightConfig, row[highlightConfig.field || props.highlightLayer || props.activeLayer])
  const muted = props.highlight != null && props.highlight !== highlightClass && !selected
  const emphasized = props.highlight != null && !muted
  const radius = boost + (selected ? 8 : emphasized ? 5 : props.scenarioMode ? 2.75 : kind.value === 'workplace' ? 3 : 4)

  const key = `${color}/${radius}/${selected}/${muted}/${emphasized}`

  if (!styles.has(key)) {
    styles.set(
      key,
      new Style({
        image: new CircleStyle({
          radius,
          fill: new Fill({ color: props.scenarioMode && !selected ? color + (muted ? '40' : 'e6') : color }),
          stroke: new Stroke({
            color: selected ? '#17394f' : muted ? '#ffffff44' : '#ffffff',
            width: selected ? 2.5 : emphasized ? 1.2 : 0.75
          })
        }),
        zIndex: selected ? 10 : emphasized ? 2 : 1
      })
    )
  }

  return styles.get(key)
}

function refresh() {
  if (!source) return

  const features = []

  for (const row of rows.value) {
    if (!validMetric(row.longitude) || !validMetric(row.latitude)) {
      continue
    }

    const x = Number(row.longitude)
    const y = Number(row.latitude)

    if (Math.abs(x) > 180 || Math.abs(y) > 85) {
      continue
    }

    const feature = new Feature({
      geometry: new Point(fromLonLat([x, y])),
      row
    })

    const id = kind.value === 'facility'
      ? row.location_id
      : kind.value === 'workplace'
        ? row.building_id
        : row.community_id

    feature.setId(String(id))
    features.push(feature)
  }

  source.clear(true)
  source.addFeatures(features)
  visibleCount.value = features.length
  layer.changed()
}

// ========================================
// 6. 视图控制方法
// ========================================

function resetView() {
  if (!map) return
  map.getView().setCenter(fromLonLat([114.30, 30.60]))
  map.getView().setZoom(10)
}

function fitFeatures() {
  if (source && !source.isEmpty()) {
    map.getView().fit(source.getExtent(), {
      padding: [55, 55, 55, 55],
      maxZoom: 15,
      duration: 250
    })
  }
}

function fitHighlighted() {
  if (!source || props.highlight == null) return
  const metric = props.highlightLayer || props.activeLayer
  const config = configs[metric]
  if (!config) return
  const extent = createEmpty()
  for (const feature of source.getFeatures()) {
    if (classifyMetric(config, feature.get('row')[config.field || metric]) === props.highlight) {
      extend(extent, feature.getGeometry().getExtent())
    }
  }
  if (!isEmpty(extent)) map.getView().fit(extent, {padding:[64,52,55,52], maxZoom:15, duration:250})
}

function locateCommunity(id) {
  if (kind.value !== 'community') return

  const feature = source?.getFeatureById(String(id))
  if (feature) {
    map.getView().animate({
      center: feature.getGeometry().getCoordinates(),
      zoom: 16,
      duration: 300
    })
  }
}

// ========================================
// 7. 生命周期与监听
// ========================================

onMounted(() => {
  source = new VectorSource()
  layer = new VectorLayer({
    source,
    style: styleFeature
  })

  map = new Map({
    target: target.value,
    layers: [
      ...createTiandituLayers(),
      layer
    ],
    view: new View({
      center: fromLonLat([114.30, 30.60]),
      zoom: 10
    })
  })

  for (const name of props.scenarioMode ? [] : ['wh_district', 'cWH_road', 'WHwater', 'cWH_buildings', 'charging_poi']) {
    const overlay = createBaseOverlay(name)
    overlays[name] = overlay
    map.getLayers().insertAt(map.getLayers().getLength() - 1, overlay)
  }
  if (props.scenarioMode) map.getLayers().insertAt(map.getLayers().getLength() - 1, districtOutlines())
  map.getLayers().insertAt(map.getLayers().getLength() - 1, createWuhanBoundaryLayer())
  analysisSource=new VectorSource()
  analysisLayer=new VectorLayer({source:analysisSource,style:f=>new Style({fill:new Fill({color:'#3185bd22'}),stroke:new Stroke({color:'#287aa5',width:2}),image:new CircleStyle({radius:5,fill:new Fill({color:f.get('kind')==='facility'?'#2266cc':f.get('covered')===true?'#26945e':f.get('covered')===false?'#c44444':'#999999'}),stroke:new Stroke({color:'#fff',width:1})})})})
  map.addLayer(analysisLayer)
  map.on('singleclick', event => {
    if(draw) return
    const feature = map.forEachFeatureAtPixel(
      event.pixel,
      f => f,
      { hitTolerance: 5, layerFilter: l => l === layer }
    )
    if (feature) {
      emit(`select-${kind.value}`, feature.get('row'))
    }
  })

  observer = new ResizeObserver(() => {
    map?.updateSize()
  })
  observer.observe(target.value)

  refresh()
  nextTick(() => {
    map?.updateSize()
  })
})

watch(rows, refresh)

watch(() => [props.selectedId, props.activeLayer, props.highlight, props.highlightLayer], () => {
  layer?.changed()
})

onBeforeUnmount(() => {
  observer?.disconnect()
  map?.setTarget(undefined)
  map?.dispose()
})

defineExpose({
  resetView,
  fitFeatures,
  fitHighlighted,
  locateCommunity,
  updateSize: () => map?.updateSize()
})
</script>

<template>
  <div class="diagnosis-map" :class="{'scenario-map': scenarioMode}">

    <!-- 地图容器 -->
    <div ref="target" class="map-target"></div>
    <SpatialTools
  v-if="!scenarioMode"
  ref="tools"
  :day-type="dayType"
  @start="startAnalysis"
  @clear="clearAnalysis"
  @result="showResult"
/>

    <!-- 当前图层标题 -->
    <div class="map-heading">
      {{ config.label }} · {{ visibleCount }} 个位置
    </div>

    <!-- 重置视图按钮 -->
    <button class="reset" @click="resetView">
      全图
    </button>

    <!-- 图例 -->
    <details class="legend" open>
      <summary>{{ config.label }}</summary>

      <div
        v-for="entry in legend"
        :key="entry.key"
      >
        <i :style="{ background: entry.color }"></i>
        {{ entry.label }}
      </div>

      <small>模型估算 · 非实时设施负荷</small>
    </details>

  </div>
</template>

<style scoped>
.diagnosis-map {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 420px;
  overflow: hidden;
  background: var(--workspace-surface-raised);
  border-radius: 8px;
}

.map-target {
  position: absolute;
  inset: 0;
}

.map-heading,
.legend,
.reset {
  position: absolute;
  background: var(--workspace-surface);
  color: var(--workspace-text);
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, .28);
}

.map-heading {
  top: 64px;
  left: 48px;
  padding: 9px 12px;
  font-size: 13px;
  font-weight: 600;
}

.reset {
  top: 12px;
  right: 12px;
  padding: 7px 12px;
  cursor: pointer;
}

.legend {
  bottom: 30px;
  left: 12px;
  padding: 12px;
  font-size: 12px;
  line-height: 1.8;
}

.legend summary {
  cursor: pointer;
  font-weight: 650;
  margin-bottom: 4px;
}
.scenario-map { min-height: 0; border-radius: 0; }
.scenario-map .map-heading { top: 12px; left: 48px; max-width: calc(100% - 123px); }
.scenario-map .legend { max-width: calc(100% - 24px); max-height: 48%; overflow: auto; }

.legend i {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 7px;
}

.legend small {
  display: block;
  color: var(--workspace-text-soft);
  margin-top: 6px;
}
</style>
