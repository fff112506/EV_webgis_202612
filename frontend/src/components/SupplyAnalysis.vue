<script setup>
import {
  ref,
  shallowRef,
  computed,
  onMounted,
  onBeforeUnmount,
  watch,
  nextTick,
} from 'vue'
import MapView from 'ol/Map.js'
import View from 'ol/View.js'
import Feature from 'ol/Feature.js'
import Point from 'ol/geom/Point.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle, Icon, Style, Fill, Stroke } from 'ol/style.js'
import { fromLonLat } from 'ol/proj.js'
import { isEmpty } from 'ol/extent.js'
import { createTiandituLayers } from '../tianditu'
import { createWuhanBoundaryLayer } from '../wuhan-boundary'
import { chargerSymbol } from '../charger-symbol'
import req from '../api/request'
import AnalysisModuleToolbar from './AnalysisModuleToolbar.vue'
import AnalysisModeNav from './AnalysisModeNav.vue'
import AnalysisFloatPanel from './AnalysisFloatPanel.vue'
import AnalysisBottomPanel from './AnalysisBottomPanel.vue'
import AnalysisRankList from './AnalysisRankList.vue'
import AnalysisDataTable from './AnalysisDataTable.vue'
import SupplyOperationsStats from './SupplyOperationsStats.vue'
import './gis-workbench.css'
import './supply-workbench.css'
import { sampleTitle, supplyTitle } from '../analysis-navigation.js'

const props = defineProps({ mode: String, embedded: Boolean, active: Boolean })
const emit = defineEmits(['change-view'])
const modeOptions = [{ id: 'supply', label: '全域设施供给' }, { id: 'sample', label: sampleTitle }]
const modes = computed({ get: () => props.mode, set: (view) => emit('change-view', view) })
const metrics = [{ id: 'orders', label: '订单量' }, { id: 'energy', label: '充电量' }]
const tabs = [
  { id: 'monthly', label: '月度趋势' }, { id: 'hourly', label: '时段规律' },
  { id: 'duration', label: '充电时长' }, { id: 'regional', label: '区域月度对比' },
]
const tableColumns = [
  { key: 'name', label: '行政区' }, { key: 'count', label: '设施数量' },
  { key: 'km2', label: '行政区面积（km²）' },
  { key: 'density', label: '设施密度（个/km²）' }, { key: 'share', label: '占全市比例' },
]
const statsTab = ref('monthly')
const statsOpen = ref(true)
const tableOpen = ref(false)
const drawerHeight = ref(32)
const workspace = ref()
const sample = computed(() => props.mode === 'sample'),
  area = ref(''),
  year = ref(0),
  calendar = ref(''),
  sid = ref(null),
  metric = ref('orders'),
  density = ref(false)
const facilities = shallowRef(null),
  ops = shallowRef(null),
  target = ref(),
  detail = ref(null),
  error = ref(''),
  baseError = ref(''),
  loading = ref(false)
const exact = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 20 })
const compact = (v) => v != null && Math.abs(v) >= 10000 ? fmt(v / 10000) + ' 万' : fmt(v)
const fmt = (v) =>
  v == null
    ? '—'
    : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const all = computed(() => facilities.value?.stations || [])
const rows = computed(() =>
  (facilities.value?.areas || [])
    .map((a) => {
      const count = all.value.filter((s) => s.district === a.name).length
      return {
        ...a,
        count,
        density: a.km2 > 0 ? count / a.km2 : null,
        share: all.value.length ? (100 * count) / all.value.length : null,
      }
    })
    .sort((a, b) =>
      density.value ? b.density - a.density : b.count - a.count,
    ),
)
const visible = computed(() =>
  all.value.filter((s) => !area.value || s.district === area.value),
)
const km = computed(() =>
  rows.value
    .filter((a) => !area.value || a.name === area.value)
    .reduce((n, a) => n + a.km2, 0),
)
const ranked = computed(() =>
  [...(ops.value?.stations || [])].sort(
    (a, b) => (b[metric.value] ?? -1) - (a[metric.value] ?? -1),
  ),
)
const catalog = shallowRef(null),
  catalogError = ref('')
let loadingCatalog = false
let loadingFacilities = false
const sampleAreas = computed(() =>
  [...new Set((catalog.value || []).map((s) => s.district).filter(Boolean))]
    .sort()
    .map((name) => ({ name })),
)
async function directory() {
  if (loadingCatalog) return
  loadingCatalog = true
  catalogError.value = ''
  try {
    catalog.value = (
      await req.get('/api/v1/supply-analysis/stations', {
        signal: lifecycle.signal,
        timeout: 30000,
      })
    ).data
  } catch {
    catalogError.value = '样本站点目录加载失败'
  } finally {
    loadingCatalog = false
  }
}
const chosen = computed(() => ranked.value.find((s) => s.id === sid.value))
const unit = computed(() => (metric.value === 'orders' ? '笔' : 'kWh'))
const source = new VectorSource(),
  boundaries = new VectorSource()
let map, controller
const lifecycle = new AbortController()
async function base() {
  if (loadingFacilities) return
  loadingFacilities = true
  baseError.value = ''
  try {
    facilities.value = (
      await req.get('/api/v1/supply-analysis/facilities', {
        signal: lifecycle.signal,
        timeout: 60000,
      })
    ).data
  } catch {
    baseError.value = '设施名录加载失败'
  } finally {
    loadingFacilities = false
  }
}
async function load() {
  controller?.abort()
  detail.value = null
  error.value = ''
  if (!sample.value) {
    loading.value = false
    return
  }
  const local = new AbortController()
  controller = local
  loading.value = true
  try {
    const r = await req.get('/api/v1/supply-analysis/operations', {
      params: {
        area: area.value,
        year: year.value,
        calendar: calendar.value,
        station: sid.value,
      },
      signal: local.signal,
      timeout: 130000,
    })
    if (!local.signal.aborted) ops.value = r.data
  } catch {
    if (!local.signal.aborted)
      error.value = ops.value
        ? '运营统计加载失败，显示上次成功结果'
        : '运营统计加载失败'
  } finally {
    if (!local.signal.aborted) loading.value = false
  }
}
watch(sample, () => {
  tableOpen.value = false
  statsOpen.value = true
  statsTab.value = 'monthly'
  drawerHeight.value = 32
  area.value = ''
  year.value = 0
  calendar.value = ''
  metric.value = 'orders'
  ops.value = null
})
watch([area, year, calendar, sample], () => {
  sid.value = null
  detail.value = null
})
watch([area, year, calendar, sample, sid], load)
const maxCount = computed(() => Math.max(1, ...rows.value.map((row) => row.count)))
const maxDensity = computed(() => Math.max(0, ...rows.value.map((row) => row.density ?? 0)))
const maxMetric = computed(() => Math.max(0, ...ranked.value.map((row) => row[metric.value] ?? 0)))
const safeRatio = (value, max) => value != null && max > 0 ? Math.max(0, value / max) : 0
const facilityTable = computed(() => rows.value.map((row) => ({ ...row, key: row.name, label: row.name })))
const rankItems = computed(() => {
  const entries = sample.value ? ranked.value : facilityTable.value
  const field = sample.value ? metric.value : density.value ? 'density' : 'count'
  const max = sample.value ? maxMetric.value : density.value ? maxDensity.value : maxCount.value
  return entries.map((row) => ({
    key: sample.value ? row.id : row.name,
    label: row.name,
    value: row[field],
    display: fmt(row[field]),
    percent: 100 * safeRatio(row[field], max),
  }))
})
const figures = computed(() => {
  if (sample.value) return [
    { label: '样本订单总量', value: ops.value?.orders, unit: '笔' },
    { label: '样本充电总量', value: ops.value?.energy, unit: 'kWh' },
    { label: '可定位样本站点', value: ops.value ? (sid.value == null ? ranked.value.length : Number(!!chosen.value)) : null, unit: '个' },
  ]
  const count = facilities.value ? visible.value.length : null
  return [
    { label: '公共充电设施 POI', value: count, unit: '个' },
    { label: '占全市名录', value: all.value.length ? (100 * count) / all.value.length : null, unit: '%' },
    { label: '设施密度', value: km.value ? count / km.value : null, unit: '个/km²' },
  ]
})
const drawerOpen = computed(() => sample.value ? statsOpen.value : tableOpen.value)
const outlineLayer = createWuhanBoundaryLayer()
const districtStyle = new Style({ stroke: new Stroke({ color: '#398698', width: 1 }) })
const selectedDistrictStyle = new Style({
  fill: new Fill({ color: '#97c5ba28' }),
  stroke: new Stroke({ color: '#217e7d', width: 2.6 }),
})
const districtLayer = new VectorLayer({
  source: boundaries,
  style: (feature) => feature.get('name') === area.value ? selectedDistrictStyle : districtStyle,
})
const stationColors = { orders: '#327e938d', energy: '#ae746093' }
const chargerIcon = chargerSymbol()
const unselectedFacilityStyles = [9, 12, 17, 22].map((width) => new Style({
  image: new Icon({ src: chargerIcon, width }),
}))
const selectedFacilityStyle = new Style({
  image: new Icon({ src: chargerSymbol('#087735', '#ffe281'), width: 27 }),
  zIndex: 3,
})
const symbolCache = new Map()
function symbol(radius, fill, selected) {
  const key = [radius, fill, selected].join()
  if (!symbolCache.has(key)) symbolCache.set(key, new Style({
    zIndex: selected ? 3 : radius > 4 ? 2 : 1,
    image: new Circle({
      radius: selected ? Math.max(7, radius) : radius,
      fill: new Fill({ color: selected ? '#b47142df' : fill }),
      stroke: new Stroke({ color: selected ? '#fff8dd' : '#f3fbfae0', width: selected ? 2.3 : 1 }),
    }),
  }))
  return symbolCache.get(key)
}
function radiusFor(value) {
  return 3 + Math.round(10 * Math.sqrt(safeRatio(value, maxMetric.value)))
}
const pointLayer = new VectorLayer({
  source,
  style: (feature, resolution) => {
    const row = feature.get('row')
    if (!sample.value) {
      if (detail.value === row) return selectedFacilityStyle
      const zoom = map.getView().getZoomForResolution(resolution)
      return unselectedFacilityStyles[zoom < 10 ? 0 : zoom < 12 ? 1 : zoom < 14 ? 2 : 3]
    }
    const value = row[metric.value]
    return symbol(radiusFor(value), value > 0 ? stationColors[metric.value] : '#6b8494a3',
      sid.value === row.id || detail.value?.id === row.id)
  },
})
function paint() {
  source.clear()
  const active = new Map(ranked.value.map((row) => [row.id, row]))
  const points = sample.value
    ? (catalog.value || [])
      .filter((row) => !area.value || row.district === area.value)
      .map((site) => ({ ...site, ...active.get(site.id), coordinates: [site.lng, site.lat] }))
    : visible.value
  const features = []
  for (const row of points) {
    const xy = row.coordinates
    if (!xy || !xy.every(Number.isFinite)) continue
    features.push(new Feature({ geometry: new Point(fromLonLat(xy)), row }))
  }
  source.addFeatures(features)
}
watch([catalog, visible, ranked, sample], paint)
watch([metric, sid, detail], () => pointLayer.changed())

function mapPadding() {
  const { clientWidth: width, clientHeight: height } = workspace.value
  const inset = (selector) => Math.min(width * .34, (workspace.value.querySelector(selector)?.offsetWidth || 0) + 38)
  const drawer = workspace.value.querySelector('.analysis-bottom:not(.is-collapsed)')
  const bottom = drawer ? Math.min(height * .65, height - drawer.offsetTop + 14) : 60
  return [68, inset('.supply-overview'), bottom, inset('.supply-filters')]
}
function locate() {
  if (!map || !props.active || !map.getSize()?.every((size) => size > 0)) return
  districtLayer.changed()
  const district = area.value && boundaries.getFeatures().find((feature) => feature.get('name') === area.value)
  const extents = district ? [district.getGeometry().getExtent()] : []
  if (!area.value) extents.push(outlineLayer.getSource().getExtent(), boundaries.getExtent())
  extents.push(source.getExtent())
  const extent = extents.find((value) => !isEmpty(value))
  if (extent) map.getView().fit(extent, { padding: mapPadding(), maxZoom: 13 })
}
function selectArea(name) {
  if (area.value === name) locate()
  else area.value = name
}
function selectStation(id) {
  const station = ranked.value.find((row) => row.id === id)
  if (!station) return
  detail.value = null
  sid.value = id
  const feature = source.getFeatures().find((f) => f.get('row').id === id)
  if (feature && map.getSize()?.every((size) => size > 0)) {
    map.getView().fit(feature.getGeometry(), {
      padding: mapPadding(), maxZoom: Math.max(12, map.getView().getZoom()), duration: 220,
    })
  }
}
function selectRank(key) {
  if (sample.value) selectStation(key)
  else selectArea(key)
}
watch([area, sample, () => sample.value ? catalog.value : facilities.value], () => {
  if (sid.value == null) locate()
}, { flush: 'post' })
watch(() => props.active, (active) => {
  if (active) nextTick(() => map?.updateSize())
})
watch(sample, (mode) => {
  if (mode && !catalog.value) directory()
  if (!mode && !facilities.value) base()
})
onMounted(() => {
  map = new MapView({
    target: target.value,
    layers: [...createTiandituLayers(), districtLayer, outlineLayer, pointLayer],
    view: new View({ center: fromLonLat([114.3, 30.58]), zoom: 10 }),
  })
  map.on('singleclick', (event) => {
    detail.value = null
    map.forEachFeatureAtPixel(event.pixel, (feature) => {
      const row = feature.get('row')
      if (sample.value && row.orders > 0) selectStation(row.id)
      else detail.value = row
      return true
    }, { layerFilter: (layer) => layer === pointLayer, hitTolerance: 4 })
  })
  outlineLayer.getSource().once('addfeature', () => {
    if (!area.value && sid.value == null) nextTick(locate)
  })
  req.get('/api/community/districts', { signal: lifecycle.signal })
    .then((result) => {
      boundaries.addFeatures(new GeoJSON().readFeatures(result, { featureProjection: 'EPSG:3857' }))
      if (sid.value == null) nextTick(locate)
    }).catch(() => {})
  load()
  if (sample.value) directory()
  else base()
})
onBeforeUnmount(() => {
  controller?.abort()
  lifecycle.abort()
  map?.dispose()
})
</script>

<template>
  <section class="supply">
    <AnalysisModuleToolbar v-if="active" :title="supplyTitle" :embedded="embedded">
      <div class="analysis-workbench-nav"><AnalysisModeNav v-model="modes" :options="modeOptions" label="供给分析功能" /></div>
    </AnalysisModuleToolbar>

    <div ref="workspace" class="gis-workspace supply-workspace" :class="{ 'has-drawer': drawerOpen }"
         :style="{ '--drawer-height': drawerHeight + '%' }">
      <main class="gis-map">
        <div ref="target" class="supply-map" aria-label="武汉市充电设施地图"></div>
        <div class="supply-map-tools">
          <span class="supply-map-scope">{{ area || '武汉市全域' }}</span>
          <AnalysisModeNav v-if="sample" v-model="metric" :options="metrics" label="站点地图指标" />
        </div>
        <button type="button" class="supply-fit" aria-label="定位至当前范围" title="定位至当前范围" @click="locate">◎</button>
        <div v-if="detail" class="supply-map-info" role="status">
          <button type="button" aria-label="关闭设施详情" @click="detail = null">×</button>
          <strong>{{ detail.name }}</strong><span>{{ detail.district }} · {{ detail.coordinates?.join(', ') }}</span>
        </div>
        <div class="supply-map-legend" aria-label="设施图例">
          <span v-if="!sample"><img :src="chargerIcon" alt="" width="18" height="18">公共充电设施 POI</span>
          <template v-else>
            <span v-if="maxMetric > 0" class="sample-scale" :title="exact.format(maxMetric) + ' ' + unit">
              <i :style="{ width: '7px', height: '7px', background: stationColors[metric] }"></i>
              <i :style="{ width: '16px', height: '16px', background: stationColors[metric] }"></i>
              <i :style="{ width: '26px', height: '26px', background: stationColors[metric] }"></i>
              {{ compact(maxMetric) }} {{ unit }}
            </span>
            <span><i class="unmeasured-dot"></i>零值或暂无指标</span>
          </template>
        </div>
      </main>

      <AnalysisFloatPanel title="分析设置" class="supply-filters">
        <label>行政区
          <select v-model="area">
            <option value="">武汉市全域</option>
            <option v-for="r in sample ? sampleAreas : rows" :key="r.name">{{ r.name }}</option>
          </select>
        </label>
        <template v-if="sample">
          <label>年份
            <select v-model="year">
              <option :value="0">全部年份</option>
              <option v-for="y in ops?.years || (year ? [year] : [])" :key="y" :value="y">{{ y }}</option>
            </select>
          </label>
          <label>日期类型
            <select v-model="calendar">
              <option value="">全部日期</option>
              <option v-for="v in ['工作日', '周末', '节假日']" :key="v">{{ v }}</option>
            </select>
          </label>
          <p class="analysis-note">节假日优先，调休上班日计入工作日。</p>
        </template>
        <p v-if="sample && catalogError" role="status">{{ catalogError }} <button type="button" @click="directory">重试</button></p>
        <p v-if="!sample && baseError" role="status">{{ baseError }} <button type="button" @click="base">重试</button></p>
      </AnalysisFloatPanel>

      <AnalysisFloatPanel :title="sample ? '运营概览' : '分析概览'" side="right" class="supply-overview">
        <dl class="supply-figures">
          <div v-for="item in figures" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd :title="item.value == null ? '暂无数据' : exact.format(item.value) + ' ' + item.unit">
              {{ sample ? compact(item.value) : fmt(item.value) }}<small v-if="item.value != null"> {{ item.unit }}</small>
            </dd>
          </div>
        </dl>

        <template v-if="sample">
          <p v-if="loading" class="analysis-note" role="status">正在读取运营统计，首次加载需聚合历史订单…</p>
          <p v-if="error" role="status">{{ error }} <button type="button" @click="load">重试</button></p>
          <p v-if="ops && !ops.orders" class="analysis-note" role="status">当前范围无订单</p>
          <p class="analysis-note">统计覆盖已接入的样本站点。全市选项汇总样本订单。</p>
          <details v-if="ops" class="supply-quality">
            <summary>数据详情</summary>
            <dl>
              <div><dt>成功关联</dt><dd>{{ fmt(ops.linked) }} 笔</dd></div>
              <div><dt>未关联</dt><dd>{{ fmt(ops.unmatched) }} 笔</dd></div>
              <div><dt>未关联中缺站点 ID</dt><dd>{{ fmt(ops.missing_id) }} 笔</dd></div>
              <div><dt>已关联但无法定位</dt><dd>{{ fmt(ops.unlocated) }} 笔</dd></div>
              <div><dt>缺少时间</dt><dd>{{ fmt(ops.undated) }} 笔</dd></div>
              <div><dt>缺少电量</dt><dd>{{ fmt(ops.orders - ops.measured) }} 笔</dd></div>
            </dl>
          </details>
          <section v-if="chosen" class="sample-selection">
            <div class="statistics-heading"><h3>{{ chosen.name }}</h3><button type="button" @click="sid = null">清除站点选择</button></div>
            <dl>
              <div><dt>日均充电量</dt><dd>{{ fmt(ops.days && ops.measured ? ops.energy / ops.days : null) }} kWh</dd></div>
              <div><dt>单均充电量</dt><dd>{{ fmt(ops.measured ? ops.energy / ops.measured : null) }} kWh</dd></div>
            </dl>
            <p class="analysis-note">单均值按有电量记录的订单计算。
              <span v-if="ops.hourly.some((n) => n > 0)">最活跃时段 {{ ops.hourly.indexOf(Math.max(...ops.hourly)) }} 时。</span>
            </p>
          </section>
        </template>
        <p v-else class="analysis-note">沿用首页充电站 POI 筛选口径，按设施点位统计。</p>

        <section class="supply-ranking">
          <div class="statistics-heading">
            <h3>{{ sample ? '样本站点排名' : '行政区设施排名' }}</h3>
            <button v-if="!sample" type="button" :aria-pressed="density" @click="density = !density">
              {{ density ? '按密度' : '按数量' }} ⇄
            </button>
            <small v-else>{{ metric === 'orders' ? '按订单量' : '按充电量' }}</small>
          </div>
          <AnalysisRankList :items="rankItems" :selected="sample ? sid : area"
                            :unit="sample ? unit : density ? '个/km²' : '个'" @select="selectRank" />
          <button v-if="!sample && facilities" type="button" class="table-entry" :aria-expanded="tableOpen"
                  @click="tableOpen = !tableOpen">{{ tableOpen ? '收起完整统计表' : '展开完整统计表' }}</button>
        </section>
      </AnalysisFloatPanel>

      <AnalysisBottomPanel v-if="!sample && tableOpen" v-model:open="tableOpen" v-model:height="drawerHeight"
                           title="行政区设施统计">
        <AnalysisDataTable :rows="facilityTable" :columns="tableColumns" label="行政区设施统计">
          <template #row-label="{ row }">
            <button type="button" :aria-pressed="area === row.name" @click="selectArea(row.name)">{{ row.name }}</button>
          </template>
          <template #count="{ row }">
            <span class="table-count"><strong>{{ fmt(row.count) }}</strong><span class="analysis-bar" aria-hidden="true">
              <i :style="{ width: 100 * safeRatio(row.count, maxCount) + '%' }"></i>
            </span></span>
          </template>
          <template #km2="{ value }">{{ fmt(value) }}</template>
          <template #density="{ value }">
            <span v-if="value != null" class="density-value" :style="{ '--density-strength': .12 + .32 * safeRatio(value, maxDensity) }">{{ fmt(value) }}</span>
            <span v-else>—</span>
          </template>
          <template #share="{ value }">{{ value == null ? '—' : fmt(value) + '%' }}</template>
        </AnalysisDataTable>
        <p class="analysis-note">密度按行政区面积计算，用于比较设施分布。</p>
      </AnalysisBottomPanel>

      <AnalysisBottomPanel v-if="sample" v-model:open="statsOpen" v-model:height="drawerHeight" title="运营统计">
        <template #actions><AnalysisModeNav v-model="statsTab" :options="tabs" label="运营统计选项" /></template>
        <SupplyOperationsStats v-if="ops" :data="ops" :tab="statsTab" :metric="metric" :year="year" :station="chosen" />
        <p v-else class="analysis-empty">{{ loading ? '正在读取运营统计…' : '暂无可展示的运营统计。' }}</p>
      </AnalysisBottomPanel>
    </div>
  </section>
</template>
