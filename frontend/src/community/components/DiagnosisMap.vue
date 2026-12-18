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
import { Style, Circle as CircleStyle, Fill, Stroke } from 'ol/style.js'
import 'ol/ol.css'
import Draw from 'ol/interaction/Draw.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { toLonLat } from 'ol/proj.js'
import SpatialTools from './SpatialTools.vue'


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
  }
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

const colors = [
  '#4b9b83',
  '#a7c875',
  '#d5b35c',
  '#df9250',
  '#b64d59'
]

const categories = {
  relatively_low_dependency: ['相对低依赖型', '#4b9b83'],
  medium_public_dependency: ['中公共依赖型', '#d5b35c'],
  high_public_dependency: ['高公共依赖型', '#df9250'],
  dual_constraint: ['双重约束型', '#b64d59'],
  coverage_constraint: ['覆盖约束型', '#854d99'],
  unavailable: ['无法评价', '#aeb5bd']
}

const spatial = {
  combined_advantage: ['综合相对优势型', '#4b9b83'],
  external_compensation: ['外部潜在补偿型', '#d5b35c'],
  internal_support: ['内部相对支撑型', '#578bab'],
  dual_constraint: categories.dual_constraint,
  unavailable: categories.unavailable
}

function numeric(label, breaks, unit = '', reverse = false, field = null) {
  return { label, breaks, unit, reverse, field }
}

const scenarioCategories = {
  balanced: ['供需相对协调型', '#459e88'],
  external_compensation: ['外部补充型', '#91b85b'],
  home_supply_shortage: ['居住地供给不足型', '#d5b35c'],
  high_public_dependency: ['公共充电高依赖型', '#df9250'],
  compound_risk: ['复合失衡风险型', '#b64d59'],
  unavailable: ['无法评估', '#aeb5bd']
}

const configs = {
  estimated_nev: numeric(
    '新能源汽车估算数量',
    [20, 50, 100, 200], '辆'
  ),
  total_demand: numeric(
    '日均总充电需求',
    [100, 300, 600, 1000], 'kWh/日'
  ),
  home_demand: numeric(
    '居住地意向充电需求',
    [100, 200, 400, 800], 'kWh/日'
  ),
  private_chargers: numeric(
    '私人充电桩估算数量',
    [10, 30, 60, 100], '个', true
  ),
  effective_capacity: numeric(
    '居住地有效供给容量',
    [200, 500, 1000, 2000], 'kWh/日', true
  ),
  home_supply: numeric(
    '居住地实际测算服务量',
    [50, 100, 300, 600], 'kWh/日', true
  ),
  home_satisfaction: numeric(
    '居住地需求满足率',
    [0.2, 0.4, 0.6, 0.8], '%', true
  ),
  home_gap: numeric(
    '居住地充电缺口',
    [100, 200, 400, 600], 'kWh/日'
  ),
  external_demand: numeric(
    '外部充电需求',
    [100, 200, 400, 800], 'kWh/日'
  ),
  comprehensive_diagnosis_type: {
    label: '综合诊断类型',
    categories
  },
  spatial_diagnosis_type: {
    label: '空间失衡类型',
    categories: spatial
  },
  nearest_distance_m: numeric(
    '最近公共设施距离',
    [500, 1000, 1500, 2000],
    'm'
  ),
  accessibility_index: numeric(
    '公共设施可达性',
    [1, 2, 4, 8],
    '',
    true
  ),
  facilities_1000m: numeric(
    '1km公共设施数量',
    [1, 5, 10, 20],
    '处',
    true
  ),
  public_dependency: numeric(
    '公共充电依赖度',
    [0.4, 0.6, 0.8, 0.9],
    '%'
  ),
  work_served: numeric(
    '工作地潜在服务量',
    [50, 100, 200, 400],
    'kWh/日',
    true
  ),
  public_demand: numeric(
    '公共充电需求',
    [50, 100, 200, 400],
    'kWh/日'
  ),
  surrounding_pressure: numeric(
    '周边设施需求压力',
    [250, 500, 1000, 2000],
    'kWh/日'
  ),
  hourly_home_served: numeric(
    '分时居住地服务量',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_work_served: numeric(
    '分时工作地服务量',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_public_demand: numeric(
    '分时公共充电需求',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_total_demand: numeric(
    '分时总充电负荷',
    [10, 20, 50, 100],
    'kWh'
  ),
  public_location_pressure: numeric(
    '公共设施需求压力',
    [250, 500, 1000, 2000],
    'kWh/日',
    false,
    'allocated_public_demand'
  ),
  workplace_capacity: numeric(
    '工作地设施供给能力',
    [20, 50, 100, 200],
    'kWh/日',
    true,
    'effective_capacity'
  ),
  scenario_diagnosis: {
  label: '综合供需诊断',
  categories: scenarioCategories,
  field: 'comprehensive_diagnosis_type'
},
}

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

function valid(v) {
  return (
    v !== null &&
    v !== undefined &&
    v !== '' &&
    Number.isFinite(Number(v))
  )
}

const palette = computed(() =>
  config.value.reverse ? [...colors].reverse() : colors
)

const legend = computed(() => {
  const c = config.value

  if (c.categories) {
    return Object.entries(c.categories)
      .filter(([key]) => key !== 'unavailable')
      .map(([, value]) => ({
        label: value[0],
        color: value[1]
      }))
  }

  const fmt = v => (
    c.unit === '%'
      ? `${Math.round(v * 100)}%`
      : `${v}${c.unit ? ' ' + c.unit : ''}`
  )

  return palette.value.map((color, i) => ({
    color,
    label: i === 0
      ? `< ${fmt(c.breaks[0])}`
      : i === 4
        ? `≥ ${fmt(c.breaks[3])}`
        : `${fmt(c.breaks[i - 1])} – < ${fmt(c.breaks[i])}`
  }))
})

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
  const boost = Math.max(0, Math.min(7, Math.round(1.4 * Math.log2(150 / resolution))))
  const row = feature.get('row')
  const c = config.value
  const v = row[c.field || props.activeLayer]

  let color = '#aeb5bd'

  if (c.categories) {
    color = c.categories[v]?.[1] || color
  } else if (valid(v)) {
    const n = Math.round(Number(v) * 1e10) / 1e10
    const idx = c.breaks.findIndex(b => n < b)
    color = palette.value[idx < 0 ? 4 : idx]
  }

  const selected = (
    kind.value === 'community' &&
    props.selectedId !== null &&
    String(row.community_id) === String(props.selectedId)
  )

  const radius = boost + (selected ? 9 : kind.value === 'workplace' ? 3 : 4)

  const key = `${color}/${radius}/${selected}`

  if (!styles.has(key)) {
    styles.set(
      key,
      new Style({
        image: new CircleStyle({
          radius,
          fill: new Fill({ color }),
          stroke: new Stroke({
            color: selected ? '#17394f' : '#ffffff',
            width: selected ? 2 : 0.7
          })
        }),
        zIndex: selected ? 10 : 1
      })
    )
  }

  return styles.get(key)
}

function refresh() {
  if (!source) return

  const features = []

  for (const row of rows.value) {
    if (!valid(row.longitude) || !valid(row.latitude)) {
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

  for (const name of ['wh_district', 'cWH_road', 'WHwater', 'cWH_buildings', 'charging_poi']) {
    const overlay = createBaseOverlay(name)
    overlays[name] = overlay
    map.getLayers().insertAt(map.getLayers().getLength() - 1, overlay)
  }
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

watch([rows, () => props.activeLayer], refresh)

watch(() => props.selectedId, () => {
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
  locateCommunity,
  updateSize: () => map?.updateSize()
})
</script>

<template>
  <div class="diagnosis-map">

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
    <div class="legend">
      <strong>{{ config.label }}</strong>

      <div
        v-for="entry in legend"
        :key="entry.label"
      >
        <i :style="{ background: entry.color }"></i>
        {{ entry.label }}
      </div>

      <div>
        <i style="background: #aeb5bd"></i>
        无数据
      </div>

      <small>模型估算 · 非实时设施负荷</small>
    </div>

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

.legend strong {
  display: block;
  margin-bottom: 4px;
}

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
