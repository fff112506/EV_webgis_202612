
<script setup>
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'

import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../../tianditu.js'
import { createWuhanBoundaryLayer } from '../../wuhan-boundary.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { fromLonLat } from 'ol/proj.js'
import {
  Style,
  Stroke,
  Fill,
  Circle as CircleStyle
} from 'ol/style.js'

import 'ol/ol.css'

// 接收父组件传入的数据
const props = defineProps({
  communities: {
    type: Array,
    default: () => []
  },
  activeLayer: {
    type: String,
    default: 'distribution'
  },
  selectedId: {
    type: [Number, String],
    default: null
  }
})

// 向父组件传递地图点击事件
const emit = defineEmits(['select-community'])

const mapTarget = ref(null)

let map = null
let communityLayer = null
let resizeObserver = null

const source = new VectorSource()

// 专题图层配置
const layerConfigs = {
   // =====================================
  // 01 小区基础特征分析
  // =====================================

  distribution: {
    name: '小区空间分布',
    field: null,
    unit: '',
    breaks: [],
    colors: ['#367EA7']
  },

  population: {
    name: '小区人口规模',
    field: 'estimated_population',
    unit: '人',
    breaks: [500, 1000, 2000, 4000],
    colors: [
      '#DCECF5',
      '#A8CDE3',
      '#6CA6CE',
      '#367EAE',
      '#174A76'
    ]
  },

  households: {
    name: '小区住户规模',
    field: 'estimated_households',
    unit: '户',
    breaks: [200, 500, 1000, 2000],
    colors: [
      '#DCEEE5',
      '#AED5C0',
      '#75B99B',
      '#3B9274',
      '#195C48'
    ]
  },

  parking: {
    name: '小区停车位数量',
    field: 'estimated_parking',
    unit: '个',
    breaks: [100, 300, 600, 1000],
    colors: [
      '#FBE8CF',
      '#F4CB92',
      '#E8A855',
      '#CC7C29',
      '#965017'
    ]
  },

  parking_ratio: {
    name: '户均停车位',
    field: 'parking_per_household',
    unit: '个/户',
    breaks: [0.2, 0.4, 0.6, 1.0],
    colors: [
      '#B84242',
      '#E68A65',
      '#F1D6A0',
      '#91C4AA',
      '#39856A'
    ]
  },

  // =====================================
  // 02 小区充电供需测算
  // =====================================

  // 新能源汽车保有量
  nev: {
    name: '新能源汽车保有量',
    field: 'estimated_nev',
    unit: '辆',
    breaks: [50, 100, 150, 200],
    colors: [
      '#DCECF5',
      '#A8CDE3',
      '#6CA6CE',
      '#367EAE',
      '#174A76'
    ]
  },

  // 私人充电桩数量
  private_chargers: {
    name: '私人充电桩数量',
    field: 'private_chargers',
    unit: '个',
    breaks: [20, 50, 80, 120],
    colors: [
      '#DCEEE5',
      '#AED5C0',
      '#75B99B',
      '#3B9274',
      '#195C48'
    ]
  },

  // 日均充电总需求
  total_demand: {
    name: '日均充电总需求',
    field: 'total_demand',
    unit: 'kWh/日',
    breaks: [300, 600, 900, 1200],
    colors: [
      '#E8E2F2',
      '#C9B8E1',
      '#A38AC9',
      '#795AA8',
      '#51377D'
    ]
  },

  // 小区内部有效充电供给
  home_supply: {
    name: '内部有效充电供给',
    field: 'home_supply',
    unit: 'kWh/日',
    breaks: [100, 200, 400, 600],
    colors: [
      '#DCEEE5',
      '#AED5C0',
      '#75B99B',
      '#3B9274',
      '#195C48'
    ]
  },

  // 内部需求满足率
  home_satisfaction: {
    name: '内部需求满足率',
    field: 'home_satisfaction',
    unit: '%',
    percent: true,
    fixedRadius: 6,
    breaks: [0.2, 0.4, 0.6, 0.8],
    colors: [
      '#B84242',
      '#E68A65',
      '#F1D6A0',
      '#91C4AA',
      '#39856A'
    ]
  },

  // 小区内部充电缺口
  home_gap: {
    name: '内部充电缺口',
    field: 'home_gap',
    unit: 'kWh/日',
    breaks: [100, 200, 400, 600],
    colors: [
      '#FBE4DF',
      '#F3B9AC',
      '#E58B79',
      '#CD5548',
      '#962D32'
    ]
  },

  // 外部充电需求
  external_demand: {
    name: '外部充电需求',
    field: 'external_demand',
    unit: 'kWh/日',
    breaks: [200, 400, 600, 900],
    colors: [
      '#FBE8CF',
      '#F4CB92',
      '#E8A855',
      '#CC7C29',
      '#965017'
    ]
  }
}

// 获取当前专题配置
function currentConfig() {
  return layerConfigs[props.activeLayer]
    || layerConfigs.distribution
}

// 根据属性值确定分级
function getLevel(value, breaks) {
  const v = Math.round(Number(value) * 1e10) / 1e10

  for (let i = 0; i < breaks.length; i++) {
    if (v < breaks[i]) {
      return i
    }
  }

  return breaks.length
}

// 小区点位动态样式
function featureStyle(feature, resolution) {
  const boost = Math.max(0, Math.min(7, Math.round(1.4 * Math.log2(150 / resolution))))
 const config = currentConfig()

  const selected =
    props.selectedId !== null &&
    String(feature.get('community_id')) ===
    String(props.selectedId)

  let color = config.colors[0]
  let radius = 5

  if (config.field) {
    const rawValue = feature.get(config.field)

    if (
      rawValue === null ||
      rawValue === undefined ||
      rawValue === '' ||
      !Number.isFinite(Number(rawValue)) ||
      Number(rawValue) < 0
    ) {
      // 缺失数据或不可用数据
      color = '#AAB4BD'
      radius = 4

    } else {
      const level = getLevel(
        Number(rawValue),
        config.breaks
      )

      color = config.colors[level]

      // 比率型专题采用固定点位大小
      // 数量型专题采用分级点位大小
      radius = config.fixedRadius ?? (4 + level)
    }
  }

  return new Style({
    image: new CircleStyle({
      radius: radius + boost + (selected ? 3 : 0),

      fill: new Fill({
        color
      }),

      stroke: new Stroke({
        color: selected ? '#17394F' : '#FFFFFF',
        width: selected ? 3 : 1
      })
    }),

    zIndex: selected ? 100 : 1
  })
}

// 将小区属性转换为空间要素
function updateFeatures() {
  const features = props.communities
    .filter(item =>
      item.longitude != null &&
      item.latitude != null &&
      Number.isFinite(Number(item.longitude)) &&
      Number.isFinite(Number(item.latitude)) &&
      Math.abs(Number(item.longitude)) <= 180 &&
      Math.abs(Number(item.latitude)) <= 90
    )
    .map(item => ({
      type: 'Feature',
      id: item.community_id,
      geometry: {
        type: 'Point',
        coordinates: [
          Number(item.longitude),
          Number(item.latitude)
        ]
      },
      properties: { ...item }
    }))

  const geojson = {
    type: 'FeatureCollection',
    features
  }

  source.clear()

  source.addFeatures(
    new GeoJSON().readFeatures(geojson, {
      dataProjection: 'EPSG:4326',
      featureProjection: 'EPSG:3857'
    })
  )
}

// 恢复武汉市全域视角
function resetView() {
  map?.getView().animate({
    center: fromLonLat([114.305, 30.593]),
    zoom: 10,
    duration: 500
  })
}

// 定位当前筛选范围
function fitFeatures() {
  if (!map || source.getFeatures().length === 0) {
    return
  }

  map.getView().fit(source.getExtent(), {
    padding: [50, 50, 50, 50],
    maxZoom: 15,
    duration: 500
  })
}

// 定位指定小区
function locateCommunity(id) {
  const feature = source.getFeatures().find(
    item =>
      String(item.get('community_id')) === String(id)
  )

  if (!feature || !map) return

  map.getView().animate({
    center: feature.getGeometry().getCoordinates(),
    zoom: 16,
    duration: 600
  })
}

// 生成图例文字
function legendLabel(index) {
  const config = currentConfig()
  const breaks = config.breaks

  if (!breaks.length) {
    return '居民小区'
  }

  // 百分比类型转换为百分数显示
  function formatValue(value) {
    if (config.percent) {
      return Number((value * 100).toFixed(2))
    }

    return value
  }

  if (index === 0) {
    return `< ${formatValue(breaks[0])} ${config.unit}`
  }

  if (index === breaks.length) {
    return `≥ ${formatValue(breaks[index - 1])} ${config.unit}`
  }

  return `${formatValue(breaks[index - 1])} — < ${formatValue(breaks[index])} ${config.unit}`
}

// 初始化地图
onMounted(() => {
  communityLayer = new VectorLayer({
    source,
    style: featureStyle
  })

  map = new Map({
    target: mapTarget.value,
    layers: [
      ...createTiandituLayers(),
      createWuhanBoundaryLayer(),
      communityLayer
    ],
    view: new View({
      center: fromLonLat([114.305, 30.593]),
      zoom: 10,
      minZoom: 8,
      maxZoom: 19
    })
  })

  // 点击小区
  map.on('singleclick', event => {
    const feature = map.forEachFeatureAtPixel(
      event.pixel,
      item => item,
      {
        hitTolerance: 5,
        layerFilter: layer => layer === communityLayer
      }
    )

    if (feature) {
      const { geometry, ...properties } =
        feature.getProperties()

      emit('select-community', properties)
    } else {
      emit('select-community', null)
    }
  })

  // 鼠标悬停反馈
  map.on('pointermove', event => {
    const hit = map.hasFeatureAtPixel(event.pixel, {
      layerFilter: layer => layer === communityLayer
    })

    map.getTargetElement().style.cursor =
      hit ? 'pointer' : ''
  })

  updateFeatures()

  // 适应父容器尺寸变化
  resizeObserver = new ResizeObserver(() => {
    map?.updateSize()
  })

  resizeObserver.observe(mapTarget.value)
})

// 筛选结果变化时更新空间要素
watch(
  () => props.communities,
  updateFeatures
)

// 专题图层变化时重新渲染
watch(
  () => props.activeLayer,
  () => communityLayer?.changed()
)

// 选中小区变化时更新高亮
watch(
  () => props.selectedId,
  () => communityLayer?.changed()
)

// 对外提供地图操作方法
defineExpose({
  resetView,
  fitFeatures,
  locateCommunity
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  map?.setTarget(undefined)
  map = null
})
</script>

<template>
  <div class="community-map-container">

    <div ref="mapTarget" class="community-map"></div>

    <!-- 地图工具栏 -->
    <div class="map-tools">
      <button @click="resetView">
        全域视角
      </button>

      <button @click="fitFeatures">
        定位筛选结果
      </button>
    </div>

    <!-- 地图图例 -->
    <div class="map-legend">
      <h4>{{ currentConfig().name }}</h4>

      <div
        v-for="(color, index) in currentConfig().colors"
        :key="index"
        class="legend-item"
      >
        <span
          class="legend-symbol"
          :style="{ backgroundColor: color }"
        ></span>

        <span>{{ legendLabel(index) }}</span>
      </div>

      <div
        v-if="currentConfig().field"
        class="legend-item"
      >
        <span
          class="legend-symbol"
          style="background: #AAB4BD"
        ></span>
        <span>数据缺失</span>
      </div>
    </div>

    <!-- 当前展示数量 -->
    <div class="map-count">
      当前显示 {{ communities.length }} 条小区记录
    </div>

  </div>
</template>

<style scoped>
.community-map-container {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 350px;
  overflow: hidden;
  border-radius: 8px;
  background: var(--workspace-surface-soft);
}

.community-map {
  position: absolute;
  inset: 0;
}

.map-tools {
  position: absolute;
  top: 14px;
  right: 14px;
  display: flex;
  gap: 8px;
}

.map-tools button {
  width: auto;
  padding: 9px 13px;
  background: var(--workspace-surface);
  color: var(--workspace-text);
  border: 1px solid var(--workspace-line);
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(0, 0, 0, .28);
}

.map-tools button:hover {
  background: var(--workspace-surface-soft);
}

.map-legend {
  position: absolute;
  bottom: 30px;
  left: 14px;
  min-width: 150px;
  padding: 12px 15px;
  background: var(--workspace-surface);
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, .28);
}

.map-legend h4 {
  margin: 0 0 10px;
  font-size: 13px;
  color: var(--workspace-text);
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 7px 0;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.legend-symbol {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  border: 1px solid var(--workspace-line);
  flex-shrink: 0;
}

.map-count {
  position: absolute;
  bottom: 30px;
  right: 14px;
  padding: 7px 12px;
  background: var(--workspace-surface);
  border-radius: 4px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}
</style>
