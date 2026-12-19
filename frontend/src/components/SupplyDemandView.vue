<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import { createTiandituLayers } from '../tianditu.js'
import { createWuhanBoundaryLayer } from '../wuhan-boundary.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle, Fill, Stroke, Style, Text } from 'ol/style.js'
import 'ol/ol.css'
import request from '../api/request'
import Icon from './SupplyIcon.vue'
import ActivityDemandEvidence from './ActivityDemandEvidence.vue'
import SupplyDemandAreaPanel from './SupplyDemandAreaPanel.vue'
import { groupAreas } from '../areaDemand.js'

defineProps({ embedded: Boolean })

const analysisDefaults = {
  district_id: 0,
  grid_size: 1000,
  drive_time_minutes: 5,
  capacity_scenario: 'reduced',
  activity_scenario: 'weekly_average',
  activity_radius_m: 5000,
}

const cityWaterLoaded=ref(false), showResidential=ref(false)
const container=ref(null), regions=ref([]), sources=ref([]), busy=ref(false), error=ref('')
const loadingSaved = ref(true)
const regionsError = ref('')
const listPageSize = 60
const areaLimit = ref(listPageSize)
const screeningLimits = ref({})
const analysisStage = ref('starting')
const analysisStageLabel = computed(() => ({
  starting: '正在提交分析',
  district: '正在计算所选行政区',
  grid: '正在生成网格和处理水域',
  demand: '正在汇总人口和充电需求',
  routing: '正在计算到站驾车时间',
  allocation: '正在分配站点容量',
  saving: '正在生成地图结果',
  loading: '正在加载新地图',
})[analysisStage.value] ?? '正在后台计算')
const result=shallowRef(null), selected=ref(null), tab=ref('insights'), settings=ref(false)
const sidebarOpen = ref(true), sidebarWidth = ref(440)
const scale = ref('city'), areaId = ref(null), showAreas = ref(false)
const areaBoundaries = shallowRef(null), areaStatistics = shallowRef(null)
const areaBusy = ref(false), areaError = ref('')
const cityResult = shallowRef(null)
const areaDistrict = computed(() => scale.value === 'district'
  ? result.value?.district.id || districtId.value || 0 : 0)
const areaBaseName = computed(() => !areaDistrict.value ? '武汉全域'
  : result.value?.district.id === areaDistrict.value ? result.value.district.name
    : regions.value.find(region => region.id === areaDistrict.value)?.name || '当前行政区')
const areaTaskName = computed(() => result.value?.district.id ? result.value.district.name : '武汉全域')
const areaOptions = computed(() => areaBoundaries.value?.features ?? [])
const activeArea = computed(() => areaOptions.value.find(feature => feature.id === areaId.value))
const areaCoverage = computed(() => areaBoundaries.value?.city_area_m2
  ? 100 * areaBoundaries.value.covered_area_m2 / areaBoundaries.value.city_area_m2 : null)
const areaRows = computed(() => showAreas.value && areaDistrict.value === areaStatistics.value?.district_id &&
  result.value?.task_id === areaStatistics.value?.task_id
  ? areaStatistics.value?.areas ?? [] : [])
const areaStats = computed(() => areaRows.value.find(area => area.id === areaId.value))
const selectedStation = ref(null)
const showBasemap = ref(true)
const metric=ref('status'), showGrid=ref(true), showStations=ref(false), showContext=ref(true), showWater=ref(true), opacity=ref(.68)
const form = ref({...analysisDefaults})
const loadedSettings = ref(null)
const activityRadiusKm = computed({
  get: () => form.value.activity_radius_m == null ? '' : form.value.activity_radius_m / 1000,
  set: value => {
    form.value.activity_radius_m = value === '' ? null : value * 1000
  },
})
const labels={water:'水域 · 不参与评价',missing_demand:'数据不足',zero_demand:'零公共充电需求',no_supply:'无可达供给',insufficient:'供给不足',sufficient:'供给充足',low_sufficient:'低需求 · 供给充足',low_insufficient:'低需求 · 服务薄弱',high_sufficient:'高需求 · 供给充足',high_insufficient:'高需求 · 供给不足',high_no_supply:'高需求 · 无可达供给'}
const networkLabels={no_supply:'覆盖盲区',insufficient:'站点容量不足',sufficient:'情景下已满足',missing_network:'路网接入不足',missing_demand:'需求数据不足',zero_demand:'零估算需求',water:'水域 · 不参与评价'}
const colors={missing_network:'#e4e7e2',water:'#bedde1',missing_demand:'#ccd1ce',zero_demand:'#e1e6e2',no_supply:'#d96f52',insufficient:'#efbe67',sufficient:'#83bda5',low_sufficient:'#c3daca',low_insufficient:'#f6e8b8',high_sufficient:'#83bda5',high_insufficient:'#e79565',high_no_supply:'#ce5946'}
const areas = computed(() => result.value?.network ? groupAreas(result.value).areas : [])
function focusArea(area) {
  const ids = new Set(area.cells.map(cell => cell.id))
  selected.value = null
  selectionSource.clear()
  selectionSource.addFeatures(source.getFeatures().filter(f => ids.has(f.get('id'))).map(f => f.clone()))
  if (selectionSource.getFeatures().length) map.getView().fit(selectionSource.getExtent(), {duration:350,padding:[40,40,40,40],maxZoom:15})
}
const metrics = computed(() => [
  { key: 'status', label: '供需分级' },
  ...(result.value?.network ? [{ key: 'station_load', label: '站点负荷' }] : []),
])
const tabs=[{key:'insights',label:'分析洞察'},{key:'overview',label:'统计概览'},{key:'evidence',label:'数据依据'},{key:'layers',label:'图层'}]
const [basemap, mapLabels] = createTiandituLayers()
const source=new VectorSource(),contextSource=new VectorSource(),stationSource=new VectorSource(),selectionSource=new VectorSource(),waterSource=new VectorSource()
const residentialSource=new VectorSource()
const residentialLayer=new VectorLayer({source:residentialSource,visible:false,style:f=>f.get('kind')==='community'?new Style({image:new Circle({radius:4,fill:new Fill({color:'#7856a4'}),stroke:new Stroke({color:'#fff',width:1})})}):new Style({fill:new Fill({color:'#be9cda22'}),stroke:new Stroke({color:'#9977b5',width:1})})})
const selectedCommunity=ref(null)
const gridCommunities=computed(()=>selected.value?residentialSource.getFeatures().filter(f=>f.get('kind')==='community'&&f.get('grid_id')===selected.value.id).map(f=>f.getProperties()):[])
const format=new GeoJSON()

const regionalData = shallowRef(null)
const regionalBusy = ref(false)
const regionalError = ref('')
const districtId = ref(null)
const streetId = ref(null)

const districtSource = new VectorSource()
const streetSource = new VectorSource()
const analysisAreaSource = new VectorSource()
const areaOutline = new Style({stroke: new Stroke({color: '#385e6099', width: 1.35, lineDash: [4, 3]})})
const selectedAreaOutline = new Style({zIndex: 1, stroke: new Stroke({color: '#125a58', width: 3.5})})
const analysisAreaLayer = new VectorLayer({source: analysisAreaSource, zIndex: 22, visible: false,
  style: feature => feature.getId() === areaId.value ? selectedAreaOutline : areaOutline})

const districtLayer = new VectorLayer({
  source: districtSource,
  zIndex: 20,
  style: feature => new Style({
    stroke: new Stroke({
      color: '#34483e',
      width: feature.get('id') === districtId.value ? 3 : 1.5
    })
  })
})

const streetLayer = new VectorLayer({
  source: streetSource,
  zIndex: 21,
  style: feature => new Style({
    stroke: new Stroke({
      color: '#53685c',
      width: feature.get('id') === streetId.value ? 3 : 1.2,
      lineDash: feature.get('id') === streetId.value
        ? undefined : [5, 3]
    })
  })
})

const districtOptions = computed(() =>
  regionalData.value?.districts.features ?? []
)

const streetOptions = computed(() =>
  (regionalData.value?.streets.features ?? []).filter(
    f => f.properties.district_id === districtId.value
      && !f.properties.is_unassigned
  )
)

const regionalStats = computed(() => {
  if (!regionalData.value) return null

  if (streetId.value != null) {
    return streetOptions.value.find(
      f => f.properties.id === streetId.value
    )?.properties
  }

  if (districtId.value != null) {
    return districtOptions.value.find(
      f => f.properties.id === districtId.value
    )?.properties
  }

  return regionalData.value.city
})

function fitRegion(source, id) {
  const feature = source.getFeatureById(id) ?? source.getFeatures().find(
    f => f.get('id') === id
  )

  if (feature) {
    map.getView().fit(feature.getGeometry().getExtent(), {
      padding: [40, 40, 40, 40],
      duration: 350,
      maxZoom: 15
    })
  }
}

let areaRequest, latestCityRequest, resizeObserver
const boundaryResults = new globalThis.Map()
const areaResults = new globalThis.Map()
watch([showAreas, areaDistrict, () => result.value?.task_id], () => {
  if (showAreas.value) refreshAreas()
})

function selectArea(id, openOverview = true) {
  areaId.value = id
  analysisAreaLayer.changed()
  selected.value = null
  selectedCommunity.value = null
  if (selectedStation.value) selectStation(null)
  selectionSource.clear()
  if (id != null) fitRegion(analysisAreaSource, id)
  else resetView()
  if (openOverview) openSidebar('overview')
}

async function refreshAreas() {
  areaRequest?.abort()
  const controller = new AbortController()
  areaRequest = controller
  const task = scale.value === 'city' && result.value?.district.id ? null : result.value?.task_id
  const district = areaDistrict.value
  if (areaBoundaries.value?.district !== district) {
    areaBoundaries.value = null
    analysisAreaSource.clear()
    areaId.value = null
  }
  areaBusy.value = true
  areaError.value = ''
  try {
    if (!areaBoundaries.value) {
      let data = boundaryResults.get(district)
      if (!data) {
        const response = await request.get('/api/v1/supply-demand/areas', {
          params: {district_id: district}, signal: controller.signal, timeout: 30000,
        })
        data = {...response.data, district}
        boundaryResults.set(district, data)
      }
      if (disposed || controller.signal.aborted) return
      areaBoundaries.value = data
      analysisAreaSource.addFeatures(format.readFeatures(data, {featureProjection: 'EPSG:4326'}))
    }
    if (controller.signal.aborted) return
    if (!task) {
      areaError.value = '请先加载武汉全域或当前行政区的供需结果，再查看片区。'
      return
    }
    const version = areaBoundaries.value.version
    const key = `${task}:${version}:${district}`
    let data = areaResults.get(key)
    if (!data) {
      const response = await request.get(`/api/v1/supply-demand/tasks/${task}/areas`, {
        params: {version, district_id: district}, signal: controller.signal, timeout: 120000,
      })
      if (response.data.task_id !== task || response.data.area_version !== version || response.data.district_id !== district) {
        throw Error('片区统计与当前任务或边界版本不一致')
      }
      data = response.data
      if (areaResults.size >= 16) areaResults.delete(areaResults.keys().next().value)
      areaResults.set(key, data)
    }
    if (!controller.signal.aborted) areaStatistics.value = data
  } catch (e) {
    if (!controller.signal.aborted) areaError.value = e.message || '片区统计加载失败'
  } finally {
    if (areaRequest === controller) areaBusy.value = false
  }
}

async function changeScale() {
  const requested = scale.value
  areaRequest?.abort()
  streetLayer.setVisible(requested === 'district' && !showAreas.value)
  if (requested === 'district') {
    form.value.district_id = districtId.value ?? (result.value?.district.id || null)
    if (result.value?.district.id === 0) changeDistrict(false)
    openSidebar('overview')
    return
  }
  form.value.district_id = 0
  districtId.value = null
  streetId.value = null
  districtLayer.changed()
  if (result.value?.district.id !== 0) await openLatestCity()
  if (scale.value !== requested || disposed) return
  openSidebar('overview')
  resetView()
}

function toggleAreas() {
  showAreas.value = !showAreas.value
  analysisAreaLayer.setVisible(showAreas.value)
  streetLayer.setVisible(scale.value === 'district' && !showAreas.value)
  if (!showAreas.value) {
    areaRequest?.abort()
    areaId.value = null
    analysisAreaLayer.changed()
    resetView()
  }
  openSidebar('overview')
}

function resizeSidebar(value) {
  const available = container.value?.parentElement?.parentElement?.clientWidth ?? 1200
  sidebarWidth.value = Math.max(310, Math.min(620, available - 380, value))
}

function startSidebarResize(event) {
  const handle = event.currentTarget
  const start = event.clientX
  const width = handle.parentElement.getBoundingClientRect().width
  handle.setPointerCapture(event.pointerId)
  const move = e => resizeSidebar(width + start - e.clientX)
  handle.addEventListener('pointermove', move)
  handle.addEventListener('lostpointercapture', () => handle.removeEventListener('pointermove', move), {once: true})
}

function changeDistrict(openOverview = true) {
  streetId.value = null
  streetSource.clear()
  selectionSource.clear()
  selected.value = null

  streetSource.addFeatures(format.readFeatures({
    type: 'FeatureCollection',
    features: streetOptions.value
  }, {featureProjection: 'EPSG:4326'}))

  districtLayer.changed()
  streetLayer.changed()

  if (districtId.value == null) {
    resetView()
  } else {
    fitRegion(districtSource, districtId.value)
  }

  if (openOverview) openSidebar('overview')
}

function changeStreet() {
  selected.value = null
  selectionSource.clear()
  streetLayer.changed()

  if (streetId.value != null) {
    fitRegion(streetSource, streetId.value)
  } else {
    fitRegion(districtSource, districtId.value)
  }

  openSidebar('overview')
}

let regionalVersion = 0, regionalRequest

async function loadRegional(data) {
  const version = ++regionalVersion
  regionalRequest?.abort()

  regionalData.value = null
  streetId.value = null
  districtSource.clear()
  streetSource.clear()
  regionalError.value = ''
  regionalBusy.value = false

  if (data.district.id !== 0) return

  regionalBusy.value = true
  regionalRequest = new AbortController()

  try {
    const response = await request.get(
      `/api/v1/supply-demand/tasks/${data.task_id}/regional`,
      {timeout: 120000, signal: regionalRequest.signal}
    )

    if (disposed || version !== regionalVersion) return

    regionalData.value = response.data

    districtSource.addFeatures(format.readFeatures(
      response.data.districts,
      {featureProjection: 'EPSG:4326'}
    ))
    if (districtId.value != null) changeDistrict(false)
  } catch (e) {
    if (version === regionalVersion) {
      regionalError.value = '行政区及街道统计加载失败'
    }
  } finally {
    if (version === regionalVersion) {
      regionalBusy.value = false
    }
  }
}

let map,contextVersion=0
const numberFormats = new globalThis.Map()
function number(value, digits = 0) {
  if (value == null) return '—'
  if (!numberFormats.has(digits)) {
    numberFormats.set(digits, new Intl.NumberFormat('zh-CN', {maximumFractionDigits: digits}))
  }
  return numberFormats.get(digits).format(Number(value))
}
const compact=n=>n==null?'—':n>=10000?`${(n/10000).toFixed(1)}万`:number(n)
const cells=computed(()=>result.value?.geojson.features||[])
const roadHatchTile = document.createElement('canvas')
roadHatchTile.width = roadHatchTile.height = 12
const hatchContext = roadHatchTile.getContext('2d')
hatchContext.strokeStyle = '#37453e'
hatchContext.lineWidth = 1.6
hatchContext.beginPath()
hatchContext.moveTo(1, 8)
hatchContext.lineTo(5, 4)
hatchContext.moveTo(7, 12)
hatchContext.lineTo(12, 7)
hatchContext.moveTo(7, 0)
hatchContext.lineTo(8, -1)
hatchContext.stroke()
const roadHatch = {
  fill: hatchContext.createPattern(roadHatchTile, 'repeat'),
  swatch: { backgroundImage: `url(${roadHatchTile.toDataURL()})` },
}
const shortDriveMinutes = 5
const gapOrange = [215, 105, 34]
const gapYellow = [246, 219, 107]
const gapSwatch = { backgroundImage: `linear-gradient(90deg, rgb(${gapOrange}), rgb(${gapYellow}))` }

function capacityGapColor(ratio) {
  const fraction = Math.max(0, Math.min(1, ratio ?? 0))
  return `rgb(${gapOrange.map((value, i) => Math.round(value + (gapYellow[i] - value) * fraction)).join(',')})`
}

const screeningGroups = computed(() => [
  {status:'no_supply', label:'覆盖盲区', swatch:{backgroundColor:'#ae3b2a'}, amountKey:'unmet_demand', amountLabel:'估算缺口'},
  {status:'insufficient', label:'容量缺口', swatch:gapSwatch, amountKey:'unmet_demand', amountLabel:'未满足需求'},
  {status:'missing_network', label:'路网接入不足', swatch:roadHatch.swatch, amountKey:'demand', amountLabel:'待核查需求'},
].map(group => {
  const grids = cells.value.filter(({properties}) => properties.service_status === group.status)
  grids.sort((a,b) => b.properties[group.amountKey] - a.properties[group.amountKey])
  return {...group, grids, total:grids.reduce((sum,{properties}) => sum + (properties[group.amountKey] ?? 0),0)}
}))

const balanceLevels = {
  no_supply: { label: '覆盖盲区', color: '#ae3b2a' },
  major_gap: { label: '满足率低于 50%', color: capacityGapColor(.25) },
  partial_gap: { label: '满足率 50% 至不足 100%', color: capacityGapColor(.75) },
  single_station: { label: '已满足 · 单站可达', color: '#b7d8b1' },
  multiple_far: { label: '已满足 · 多站可达，最近超 5 分钟', color: '#8ebf9a' },
  multiple_near: { label: '已满足 · 多站可达，最近 5 分钟内', color: '#348965' },
}

function balanceLevel(grid) {
  if (grid.service_status === 'no_supply') return 'no_supply'
  if (grid.service_status === 'insufficient') return grid.ratio < 0.5 ? 'major_gap' : 'partial_gap'
  if (grid.service_status !== 'sufficient') return null
  if (grid.station_count === 1) return 'single_station'
  return grid.nearest_station_minutes <= shortDriveMinutes ? 'multiple_near' : 'multiple_far'
}

const balanceLegend = computed(() => {
  const counts = {}
  for (const {properties} of cells.value) {
    const level = balanceLevel(properties)
    if (level) counts[level] = (counts[level] || 0) + 1
  }
  return Object.entries(balanceLevels).map(([key, level]) => ({ ...level, count: counts[key] || 0 }))
})
function measureServiceGap(features) {
  let gapArea = 0
  let assessedArea = 0
  let unmetDemand = 0
  let assessedDemand = 0
  let uncheckedGrids = 0
  let uncheckedDemand = 0
  let assessedGrids = 0
  let blindGrids = 0
  let capacityGapGrids = 0
  for (const {properties: grid} of features) {
    if (grid.service_status === 'missing_network') {
      uncheckedGrids++
      uncheckedDemand += grid.demand ?? 0
      continue
    }
    if (!(grid.demand > 0)) continue
    const isGap = grid.service_status === 'no_supply' || grid.service_status === 'insufficient'
    if (!isGap && grid.service_status !== 'sufficient') continue
    assessedGrids++
    if (grid.service_status === 'no_supply') blindGrids++
    if (grid.service_status === 'insufficient') capacityGapGrids++
    assessedArea += grid.area_m2
    assessedDemand += grid.demand
    if (isGap) {
      gapArea += grid.area_m2
      unmetDemand += grid.unmet_demand ?? 0
    }
  }
  return {
    gapArea, assessedArea, unmetDemand, assessedDemand, uncheckedGrids, uncheckedDemand,
    assessedGrids, blindGrids, capacityGapGrids,
    areaPercent: assessedArea ? 100 * gapArea / assessedArea : null,
    demandPercent: assessedDemand ? 100 * unmetDemand / assessedDemand : null,
  }
}

const serviceGap = computed(() => measureServiceGap(cells.value))
const stationsById = computed(() => new globalThis.Map((result.value?.stations?.features ?? [])
  .map(({properties}) => [properties.id, properties])))
const selectedAllocations = computed(() => (selected.value?.station_allocations ?? []).map(allocation => {
  const station = stationsById.value.get(allocation.station_id)
  return {
    ...allocation,
    station,
    remaining: station ? Math.max(0, station.capacity - station.allocated_sessions) : null,
  }
}))

const stationLoadLevels = {
  high: { label: '≥90%', color: '#a94630' },
  medium: { label: '50%–不足 90%', color: '#d3923f' },
  low: { label: '大于 0%–不足 50%', color: '#31846d' },
  zero: { label: '未获分配', color: '#a6aca8' },
  unavailable: { label: '路网未接入', color: '#545e59' },
}

function stationLoadLevel(station) {
  if (!station.road_connected || !(station.capacity > 0)) return 'unavailable'
  const ratio = station.allocated_sessions / station.capacity
  if (ratio >= 0.9) return 'high'
  if (ratio >= 0.5) return 'medium'
  return ratio > 0 ? 'low' : 'zero'
}

const loadStations = computed(() => (result.value?.stations?.features || [])
  .map(({properties}) => properties)
  .filter(station => Number.isFinite(station.allocated_sessions)))
const stationLoads = computed(() => {
  const ranked = [...loadStations.value].sort((a, b) => b.allocated_sessions - a.allocated_sessions)
  const byLevel = {}
  for (const station of ranked) {
    const level = stationLoadLevel(station)
    byLevel[level] = (byLevel[level] || 0) + 1
  }
  return {
    top: ranked.filter(station => station.allocated_sessions > 0).slice(0, 8),
    max: ranked[0]?.allocated_sessions || 0,
    byLevel,
    highCount: byLevel.high || 0,
    connectedCount: ranked.length - (byLevel.unavailable || 0),
    total: ranked.reduce((sum, station) => sum + station.allocated_sessions, 0),
  }
})
const stats=computed(()=>result.value?.statistics||{})
const regionName = computed(() => showAreas.value
  ? activeArea.value?.properties.name || `${areaBaseName.value} · 片区`
  : regionalStats.value?.name || result.value?.district.name || '武汉市')
const totalArea=computed(()=>Object.values(stats.value.area_m2||{}).reduce((a,b)=>a+b,0))
const priorityCount=computed(()=>stats.value.priority_grid_count??((stats.value.counts?.insufficient||0)+(stats.value.counts?.no_supply||0)))
const priorityPercent=computed(()=>totalArea.value?100*(stats.value.priority_area_m2??((stats.value.area_m2?.insufficient||0)+(stats.value.area_m2?.no_supply||0)))/totalArea.value:null)
const ranking=computed(()=>cells.value.filter(f=>result.value?.classification?f.properties.is_priority:['insufficient','no_supply'].includes(f.properties.status)).sort((a,b)=>result.value?.classification?(b.properties.unmet_demand-a.properties.unmet_demand||a.properties.ratio-b.properties.ratio):a.properties.ratio-b.properties.ratio).slice(0,5))
const weakServiceRanking=computed(()=>cells.value.filter(f=>f.properties.status==='low_insufficient').sort((a,b)=>((b.properties.nearest_station_minutes??b.properties.nearest_station_m??1e9)-(a.properties.nearest_station_minutes??a.properties.nearest_station_m??1e9))||(b.properties.demand-a.properties.demand)).slice(0,5))
const maxValue=computed(()=>Math.max(1,...cells.value.map(f=>f.properties[metric.value]||0)))
const activeSource=computed(()=>result.value ? result.value.population_source : sources.value[0])
const populationMode=computed(()=>result.value?(result.value.parameters.population_method||'building'):'raster')
const isDirty = computed(() => result.value && JSON.stringify({
  ...form.value,
  district_id: scale.value === 'district' ? form.value.district_id : result.value.district.id,
}) !== loadedSettings.value)
const canAnalyze = computed(() => !busy.value && form.value.district_id != null)
const gridStyles = new globalThis.Map()
const layer=new VectorLayer({source,opacity:opacity.value,style:f=>{
  const p=f.getProperties();const status=p.service_status||p.status;let color=colors[status]||'#ccd1ce'
  if (metric.value === 'status' && status === 'missing_network') return roadHatchStyle
  if (metric.value === 'station_load' && status !== 'water') return stationBackdropStyle
  if (metric.value === 'status' && p.service_status) {
    color = status === 'insufficient' ? capacityGapColor(p.ratio) : balanceLevels[balanceLevel(p)]?.color || color
  }
  if(metric.value==='status'&&!p.service_status&&['insufficient','high_insufficient'].includes(status)&&p.ratio<.5)color='#dc825c'
  if(!['status','station_load'].includes(metric.value)&&p.status!=='water'){const t=Math.min(1,(p[metric.value]||0)/maxValue.value);color=p[metric.value]==null?'#ccd1ce':`rgb(${Math.round(224-190*t)},${Math.round(239-128*t)},${Math.round(228-138*t)})`}
  if (!gridStyles.has(color)) gridStyles.set(color, new Style({fill:new Fill({color}),stroke:new Stroke({color:'#ffffffbb',width:.7})}))
  return gridStyles.get(color)
}})
const roadHatchStyle = new Style({
  zIndex: 1,
  fill: new Fill({ color: roadHatch.fill }),
  stroke: new Stroke({ color: '#37453e', width: 1.25, lineDash: [4, 3] }),
})
const stationBackdropStyle = new Style({
  fill: new Fill({ color: 'rgba(230,233,226,.3)' }),
  stroke: new Stroke({ color: '#b3bcb470', width: 0.5 }),
})
const contextLayer=new VectorLayer({source:contextSource,style:f=>{
  const kind=f.get('kind');return new Style({zIndex:kind==='road'?2:kind==='water'?1:0,fill:kind==='water'?new Fill({color:'#bedde1'}):kind==='boundary'&&!showBasemap.value?new Fill({color:'#e7ece1'}):undefined,stroke:new Stroke({color:kind==='water'?'#b5d4d9':kind==='road'?'#fff':'#94b8a5',width:kind==='road'?2:1})})
}})
const boundaryLayer=new VectorLayer({source:contextSource,style:f=>f.get('kind')==='boundary'?new Style({stroke:new Stroke({color:'#3f7b64',width:1.7})}):undefined})
const waterLayer=new VectorLayer({source:waterSource,style:new Style({fill:new Fill({color:'#bedde1'})})})
const stationLocationStyle = new Style({image:new Circle({radius:5.5,fill:new Fill({color:'#227b68'}),stroke:new Stroke({color:'#fff',width:2})}),text:new Text({text:'ϟ',font:'bold 10px sans-serif',fill:new Fill({color:'#fff'})})})
const focusedStationStyle = new Style({
  zIndex: 100,
  image: new Circle({radius: 9, fill: new Fill({color:'#227b68'}), stroke: new Stroke({color:'#fff', width:3})}),
})
const stationLayer = new VectorLayer({
  source: stationSource,
  visible: showStations.value,
  style: feature => {
    if (metric.value !== 'station_load') {
      return selectedStation.value?.id === feature.get('id') ? focusedStationStyle : stationLocationStyle
    }
    const station = feature.getProperties()
    const level = stationLoadLevel(station)
    const color = stationLoadLevels[level].color
    const active = selectedStation.value?.id === station.id
    const allocated = Math.max(0, station.allocated_sessions || 0)
    const radius = 4 + 12 * Math.sqrt(allocated / Math.max(1, stationLoads.value.max))
    return new Style({
      zIndex: active ? 100 : radius,
      image: new Circle({
        radius: active ? radius + 2 : radius,
        fill: new Fill({ color: level === 'unavailable' || level === 'zero' ? '#ffffffdd' : color }),
        stroke: new Stroke({ color: active ? '#152c25' : allocated ? '#fff' : color, width: active ? 3 : 1.4 }),
      }),
    })
  },
})
const selectionLayer=new VectorLayer({source:selectionSource,style:new Style({stroke:new Stroke({color:'#123e35',width:2.5}),fill:new Fill({color:'#ffffff11'})})})
function openSidebar(key) {
  tab.value = key
  sidebarOpen.value = true
  settings.value = false
}

function choose(f) {
  selected.value = f.getProperties()
  selectionSource.clear()
  selectionSource.addFeature(f.clone())
  openSidebar('insights')
}
function selectMetric(key) {
  if (metric.value === key) return
  metric.value = key
  selected.value = null
  selectedStation.value = null
  selectionSource.clear()
  showStations.value = key === 'station_load'
  stationLayer.setVisible(showStations.value)
  layer.changed()
  stationLayer.changed()
}

function selectStation(station) {
  selectedStation.value = station
  if (station) openSidebar('insights')
  stationLayer.changed()
}

function locateStation(station) {
  const point = stationSource.getFeatures().find(feature => feature.get('id') === station.id)
  if (!point) return
  showStations.value = true
  stationLayer.setVisible(true)
  selectStation(station)
  const view = map.getView()
  view.animate({ center: point.getGeometry().getCoordinates(), zoom: Math.max(view.getZoom(), 13), duration: 350 })
}

function chooseRow(f){const target=source.getFeatures().find(x=>x.get('id')===f.properties.id);if(target){choose(target);map.getView().fit(target.getGeometry().getExtent(),{duration:400,padding:[120,120,120,120],maxZoom:14})}}
async function loadContext(id, boundaryOnly = false) {
  const version = ++contextVersion
  try {
    const {data} = await request.get('/api/v1/supply-demand/context', {
      params: {district_id: id, ...(boundaryOnly ? {boundary_only: true} : {})},
      timeout: 30000,
    })
    if (version !== contextVersion) return
    contextSource.clear()
    contextSource.addFeatures(format.readFeatures(data, {featureProjection:'EPSG:4326'}))
    if (!result.value && contextSource.getFeatures().length) {
      map.getView().fit(contextSource.getExtent(), {padding:[45,45,45,45],maxZoom:13})
    }
  } catch {
    if (version === contextVersion) error.value = '道路与边界加载失败，可继续查看供需分析。'
  }
}
function display(data, scope = data.district.id) {
  if (disposed) return
  if (data.district.id === 0) cityResult.value = data
  else scale.value = 'district'
  result.value = data
  loadSettings(data)
  if (scope !== data.district.id) {
    form.value.district_id = scope
    changeRegion()
  }
  districtId.value = data.district.id === 0 && scope !== 0 ? scope : null
  loadRegional(data)
  metric.value = 'status'
  areaLimit.value = listPageSize
  screeningLimits.value = {}
  showStations.value = false
  stationLayer.setVisible(false)
  selected.value = null
  selectedStation.value = null
  selectedCommunity.value = null
  selectionSource.clear()

  const projection = {featureProjection: 'EPSG:4326'}
  for (const [vectorSource, geojson] of [
    [source, data.geojson], [waterSource, data.water_geojson],
    [stationSource, data.stations], [residentialSource, data.residential_geojson],
  ]) {
    vectorSource.clear()
    if (geojson) vectorSource.addFeatures(format.readFeatures(geojson, projection))
  }
  nextTick(() => {
    if (disposed || !source.getFeatures().length) return
    map.updateSize()
    if (showAreas.value && areaId.value != null) fitRegion(analysisAreaSource, areaId.value)
    else map.getView().fit(source.getExtent(), {padding: [24,34,30,34], maxZoom: 14})
  })
  layer.changed()
  stationLayer.changed()
  showContext.value = data.district.id !== 0
  contextLayer.setVisible(showContext.value)
  loadContext(data.district.id, !showContext.value)

  const url = new URL(location.href)
  url.searchParams.delete('job')
  url.searchParams.set('task', data.task_id)
  history.replaceState(null, '', url)
}
let disposed = false

function changeRegion() {
  const id = form.value.district_id
  form.value.grid_size = regions.value.find(region => region.id === id)?.recommended_grid_size ?? (id === 0 ? 1000 : 500)
}

function loadSettings(data) {
  const saved = data.parameters
  const capacity = data.capacity_per_station_day
  const presetByCapacity = {70:'reduced', 90:'conservative', 110:'baseline', 130:'optimistic'}
  form.value = {
    ...analysisDefaults,
    district_id: data.district.id,
    grid_size: saved.grid_size,
    drive_time_minutes: [5, 10].includes(saved.drive_time_minutes) ? saved.drive_time_minutes : analysisDefaults.drive_time_minutes,
    capacity_scenario: presetByCapacity[capacity] ?? analysisDefaults.capacity_scenario,
    activity_scenario: saved.activity_scenario ?? analysisDefaults.activity_scenario,
    activity_radius_m: saved.activity_radius_m ?? analysisDefaults.activity_radius_m,
  }
  loadedSettings.value = JSON.stringify(form.value)
}

async function openLatestCity() {
  try {
    latestCityRequest ??= (async () => {
      if (cityResult.value) return cityResult.value
      const {data} = await request.get('/api/v1/supply-demand/city-jobs/latest')
      if (data.task_id && !disposed && !busy.value) {
        const saved = await request.get(`/api/v1/supply-demand/tasks/${data.task_id}`, {
          params: {view:'map'}, timeout:30000,
        })
        return saved.data
      }
    })().finally(() => { latestCityRequest = null })
    const data = await latestCityRequest
    if (!data || disposed || busy.value) return
    cityResult.value = data
    if (result.value?.task_id !== data.task_id && (scale.value !== 'district' || !result.value)) {
      display(data, form.value.district_id ?? 0)
    }
  } catch {
    // Older backends and installations without a saved global result can run a fresh analysis.
  }
}

function selectRegion() {
  const id = form.value.district_id
  if (result.value?.district.id === 0) {
    districtId.value = id || null
    changeDistrict()
  } else if (id === 0 && !loadingSaved.value) {
    openLatestCity()
  } else {
    changeRegion()
  }
}

function toggleContext() {
  contextLayer.setVisible(showContext.value)
  if (showContext.value && result.value?.district.id === 0) loadContext(0)
}

function toggleBasemap() {
  basemap.setVisible(showBasemap.value)
  mapLabels.setVisible(showBasemap.value)
  contextLayer.changed()
}

async function loadCityJob(taskId) {
  for (let attempt = 0; attempt < 240 && !disposed; attempt++) {
    const {data} = await request.get(`/api/v1/supply-demand/city-jobs/${taskId}`)
    analysisStage.value = data.stage ?? 'starting'
    if (data.status === 'complete') {
      analysisStage.value = 'loading'
      const saved = await request.get(`/api/v1/supply-demand/tasks/${taskId}`, {params:{view:'map'}, timeout:30000})
      if (!disposed) display(saved.data)
      return
    }
    if (data.status === 'failed') throw new Error(data.message)
    await new Promise(resolve => setTimeout(resolve, 2500))
  }
  if (!disposed) throw new Error('全域任务仍在计算，请稍后刷新此页查看进度。')
}

async function analyze() {
  if (!canAnalyze.value) return
  if (!(form.value.activity_radius_m >= 500 && form.value.activity_radius_m <= 20000)) {
    settings.value = true
    error.value = '活动 POI 搜索半径须为 0.5–20 公里。'
    return
  }
  busy.value = true
  analysisStage.value = form.value.district_id === 0 ? 'starting' : 'district'
  error.value = ''
  settings.value = false
  try {
    if (form.value.district_id === 0) {
      const {data} = await request.post('/api/v1/supply-demand/city-jobs', form.value)
      const url = new URL(location.href)
      url.searchParams.delete('task')
      url.searchParams.set('job', data.task_id)
      history.replaceState(null, '', url)
      await loadCityJob(data.task_id)
    } else {
      const {data} = await request.post('/api/v1/supply-demand/analyze', form.value, {timeout:180000})
      display(data)
    }
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
function download() {
  if (!result.value) return
  const a = document.createElement('a')
  if (!result.value.preview) {
    const file = URL.createObjectURL(new Blob([JSON.stringify(result.value,null,2)], { type:'application/json' }))
    a.href = file
    a.download = `supply-demand-${result.value.task_id}.json`
    a.click()
    setTimeout(() => URL.revokeObjectURL(file), 1000)
    return
  }
  a.href = new URL(`/api/v1/supply-demand/tasks/${result.value.task_id}/download`, request.defaults.baseURL || location.origin).href
  a.click()
}
function resetView() {
  if (showAreas.value && areaId.value != null) fitRegion(analysisAreaSource, areaId.value)
  else if (streetId.value != null) fitRegion(streetSource, streetId.value)
  else if (districtId.value != null && regionalStats.value) fitRegion(districtSource, districtId.value)
  else {
    const extent = source.getFeatures().length ? source.getExtent() : contextSource.getExtent()
    if (extent.every(Number.isFinite)) map.getView().fit(extent, {padding:[24,34,30,34],duration:350})
  }
}
onMounted(async()=>{
  map=new Map({target:container.value,layers:[basemap,contextLayer,layer,waterLayer,boundaryLayer,mapLabels,createWuhanBoundaryLayer('EPSG:4326'),residentialLayer,stationLayer,selectionLayer,
districtLayer,streetLayer,analysisAreaLayer],view:new View({projection:'EPSG:4326',center:[114.3,30.6],zoom:11})})
  resizeObserver = new ResizeObserver(() => map.updateSize())
  resizeObserver.observe(container.value)
  map.on('singleclick', e => {
    if (metric.value === 'station_load') {
      const station = map.forEachFeatureAtPixel(e.pixel, f => f.getProperties(), {
        layerFilter: l => l === stationLayer, hitTolerance: 4,
      })
      selectStation(station || null)
      if (station || !showAreas.value) return
    }
    if (showAreas.value) {
      const area = analysisAreaSource.getFeaturesAtCoordinate(e.coordinate)[0]
      if (area && area.getId() !== areaId.value) {
        selectArea(area.getId())
        return
      }
      if (metric.value === 'station_load') return
    }
    selectedCommunity.value=map.forEachFeatureAtPixel(e.pixel,(f,l)=>l===residentialLayer&&f.get('kind')==='community'?f.getProperties():undefined)||null
    const feature=map.forEachFeatureAtPixel(e.pixel,(f,l)=>l===layer?f:undefined)
    if (feature) choose(feature)
    else {
      selected.value = null
      selectionSource.clear()
    }
  })
  request.get('/api/v1/supply-demand/regions').then(({data}) => {
    regions.value = data
  }).catch(() => {
    regionsError.value = '行政区列表加载失败，请刷新页面重试。'
  })
  request.get('/api/v1/supply-demand/population-sources').then(({data}) => {
    sources.value = data
  }).catch(() => {
    // A saved result includes its population source.
  })
  const params = new URLSearchParams(location.search)
  const task = params.get('task')
  const job = params.get('job')
  try {
    if (task) {
      const saved = await request.get(`/api/v1/supply-demand/tasks/${encodeURIComponent(task)}`, {params:{view:'map'}, timeout:30000})
      display(saved.data)
    } else if (job) {
      busy.value = true
      analysisStage.value = 'starting'
      await loadCityJob(encodeURIComponent(job))
    } else {
      await openLatestCity()
      if (!result.value && !busy.value && !disposed) loadContext(form.value.district_id,form.value.district_id===0)
    }
  } catch (e) {
    error.value = e.message
  } finally {
    loadingSaved.value = false
    if (job && !task) busy.value = false
  }
})
onBeforeUnmount(()=>{
  disposed = true
  contextVersion++
  areaRequest?.abort()
  regionalRequest?.abort()
  resizeObserver?.disconnect()
  map?.setTarget(undefined)
})
</script>

<template>
<div class="sd-workspace">
  <nav class="sd-rail" aria-label="分析导航">
    <button :class="{active:sidebarOpen&&tab==='insights'&&!settings}" @click="openSidebar('insights')"><Icon name="grid"/><span>洞察</span></button>
    <button :class="{active:sidebarOpen&&tab==='overview'&&!settings}" @click="openSidebar('overview')"><Icon name="chart"/><span>统计</span></button>
    <button :class="{active:sidebarOpen&&tab==='layers'&&!settings}" @click="openSidebar('layers')"><Icon name="layers"/><span>图层</span></button>
    <button :class="{active:settings}" @click="settings=!settings"><Icon name="sliders"/><span>参数</span></button>
    <button :class="{active:sidebarOpen&&tab==='evidence'&&!settings}" @click="openSidebar('evidence')"><Icon name="info"/><span>数据</span></button>
    <button :disabled="!result" @click="download"><Icon name="download"/><span>导出</span></button>
  </nav>
  <div class="sd-body">
    <h1 v-if="!embedded" class="sd-standalone-title">城市充电供需平衡概览</h1>
    <div class="sd-header" role="group" aria-label="供需分析工具栏">
      <div class="sd-actions">
        <label class="sd-region"><span>分析尺度</span>
          <select v-model="scale" aria-label="分析尺度" :disabled="busy || loadingSaved" @change="changeScale">
            <option value="city">武汉全域</option>
            <option value="district">行政区</option>
          </select>
        </label>
        <label v-if="scale === 'district'" class="sd-region"><span>行政区</span>
          <select v-model="form.district_id" aria-label="分析范围" :disabled="busy" @change="selectRegion">
            <option :value="null">选择行政区</option>
            <option v-for="region in regions.filter(region => region.id !== 0)"
                    :key="region.id" :value="region.id">{{region.name}}</option>
          </select>
        </label>
        <button class="sd-secondary" type="button" :aria-pressed="showAreas" :disabled="!result" @click="toggleAreas">
          {{showAreas ? '返回区域概览' : '查看片区'}}
        </button>
        <label v-if="showAreas" class="sd-region"><span>片区</span>
          <select :value="areaId ?? ''" aria-label="选择片区" :disabled="!areaOptions.length"
                  @change="selectArea($event.target.value === '' ? null : Number($event.target.value))">
            <option value="">选择片区</option>
            <option v-for="feature in areaOptions" :key="feature.id" :value="feature.id">{{feature.properties.name}}</option>
          </select>
        </label>

        <label v-if="!showAreas && result?.district.id === 0 && districtId != null && streetOptions.length" class="sd-region">
            <select v-model="streetId"
                    aria-label="街道统计范围" :disabled="busy"
                    @change="changeStreet">
              <option :value="null">全部街道</option>
              <option v-for="f in streetOptions"
                      :key="f.properties.id"
                      :value="f.properties.id">
                {{f.properties.name}}
              </option>
            </select>
        </label>

        <nav v-if="result" class="sd-map-views" aria-label="地图视图">
          <button v-for="m in metrics" :key="m.key" type="button" :aria-pressed="metric===m.key"
                  @click="selectMetric(m.key)">{{m.label}}</button>
        </nav>
        <button class="sd-secondary sd-settings-toggle" @click="settings=!settings"><Icon name="sliders" :size="16"/>分析设置</button>
        <button class="sd-primary" :disabled="!canAnalyze"
                @click="analyze"><span :class="{'sd-spin':busy}"><Icon :name="busy?'target':'bolt'" :size="17"/></span>{{busy ? '正在计算' : scale === 'district' ? '运行区级分析' : '运行分析'}}</button>
        <button class="sd-secondary" type="button" aria-controls="sd-sidebar" :aria-expanded="sidebarOpen" @click="sidebarOpen=!sidebarOpen">{{sidebarOpen?'收起侧栏':'展开侧栏'}}</button>
      </div>
    </div>
    <div v-if="regionsError" class="sd-alert" role="alert">{{regionsError}}</div>
    <div v-if="error" class="sd-alert" role="alert"><Icon name="info" :size="17"/>{{error}}<button @click="error=''">×</button></div><div v-if="result&&!result.water_mask" class="sd-dirty">旧结果尚未扣除水域，请点击“运行分析”重新计算。</div><div v-if="result&&!result.classification" class="sd-dirty">这是旧版需求圈结果，尚未区分需求高低，请重新运行分析。</div><div v-if="result&&result.district.id!==0&&!result.residential_context" class="sd-dirty">旧任务未含住宅统计及分担情景，请重新运行分析。</div><div v-if="result&&!result.activity_model" class="sd-dirty">这是历史居民需求结果，未含到访需求。选择“居民＋POI活动分配”并重新运行可生成新版结果。</div><div v-if="isDirty" class="sd-dirty">{{districtId != null ? '当前按已有全域结果查看分区统计。点击“运行区级分析”按所选区重新计算。' : '分析范围或参数已修改，当前显示上次结果。请运行分析以更新。'}}</div>
    <div v-if="busy && result" class="sd-dirty" role="status">
      {{analysisStageLabel}}，当前可继续查看上次结果。
    </div>
    <div class="sd-content" :class="{'sd-map-only':!sidebarOpen}" :style="{'--sd-sidebar-width': `${sidebarWidth}px`}">
      <section class="sd-map-panel" aria-label="供需分析地图"><div ref="container" class="sd-map"></div><div class="sd-map-title"><i class="sd-live"></i>{{regionName}}<span></span>{{result?.parameters.grid_size||form.grid_size}}m 规则网格</div><details class="sd-legend" open><summary>{{metric==='status'?'供需分级':'站点负荷'}}</summary><template v-if="metric==='status'"><template v-if="result?.network">
          <div v-for="level in balanceLegend" :key="level.label"><i :style="{background:level.color}"></i>{{level.label}}<span>{{level.count}} 格</span></div>
          <div><i :style="roadHatch.swatch"></i>路网接入不足</div>
          <div class="sd-note">容量缺口颜色随满足率由橙到黄</div>
          <div class="sd-note">当前情景 {{number(result.network.drive_time_minutes,1)}} 分钟 · {{number(result.capacity_per_station_day,1)}} 次/站/天</div>
        </template><template v-else-if="result?.classification"><div><i style="background:#83bda5"></i>高需求 · 供给充足</div><div><i style="background:#c3daca"></i>低需求 · 供给充足</div><div><i style="background:#f6e8b8"></i>低需求 · 服务薄弱 <span>不列重点</span></div><div><i style="background:#e79565"></i>高需求 · 供给不足</div><div><i style="background:#ce5946"></i>高需求 · 无可达供给</div><div class="sd-note">需求分界 {{result.classification.high_demand_threshold_per_km2}} 次/km²/天 · 研究设定</div></template><template v-else><div><i style="background:#83bda5"></i>旧版供给充足</div><div><i style="background:#efbe67"></i>旧版供给不足</div><div><i style="background:#d96f52"></i>旧版无可达供给</div></template><div><i style="background:#ccd1ce"></i>数据不足 / 零估算需求</div><div v-if="result?.water_mask"><i style="background:#bedde1"></i>水域 <span>不参与评价</span></div></template><template v-else-if="metric==='station_load'">
          <div class="sd-note">颜色表示情景容量占用率</div>
          <div v-for="(level, key) in stationLoadLevels" :key="key"><i class="sd-load-dot" :class="{hollow:key==='zero'||key==='unavailable'}" :style="{color:level.color}"></i>{{level.label}}<span>{{number(stationLoads.byLevel[key] || 0)}} 站</span></div>
          <div class="sd-note">点越大，分配次数越多</div>
        </template></details><button class="sd-fit" title="定位分析范围" @click="resetView"><Icon name="target"/></button><div class="sd-map-footer"><span>WGS84 · EPSG:4326</span></div>
        <div v-if="!result && (busy || loadingSaved)" class="sd-loading" role="status">
          <span class="sd-spin"><Icon name="target" :size="26"/></span>
          <strong>{{busy ? analysisStageLabel : '正在加载上次分析结果'}}</strong>
          <small v-if="busy && form.district_id===0">全域分析在后台运行</small>
        </div><div v-if="!result && !busy && !loadingSaved" class="sd-empty"><Icon name="layers" :size="32"/><strong>从一次分析开始</strong><p>选择行政区，运行人口与设施供需分析。</p><button class="sd-primary" @click="settings=true">配置分析参数</button></div>
        <div v-if="settings" class="sd-settings">
          <div class="sd-panel-heading">
            <h2>分析设置</h2>
            <button class="sd-icon-button" type="button" aria-label="关闭参数" @click="settings=false"><Icon name="close"/></button>
          </div>
          <form @submit.prevent="analyze">
            <fieldset :disabled="busy">
              <label>到站驾车阈值
                <select v-model.number="form.drive_time_minutes">
                  <option :value="5">5 分钟</option>
                  <option :value="10">10 分钟</option>
                </select>
              </label>
              <label>理论容量情景
                <select v-model="form.capacity_scenario">
                  <option value="reduced">低容量 · 70 次/站/天</option>
                  <option value="conservative">保守 · 90 次/站/天</option>
                  <option value="baseline">基准 · 110 次/站/天</option>
                  <option value="optimistic">乐观 · 130 次/站/天</option>
                </select>
              </label>
              <label>活动情景
                <select v-model="form.activity_scenario">
                  <option value="weekly_average">周平均</option>
                  <option value="weekday">工作日</option>
                  <option value="weekend">周末</option>
                </select>
                <small>调整需求落点，来源需求总量保持不变。</small>
              </label>
              <details class="sd-advanced">
                <summary>高级设置</summary>
                <label>活动 POI 搜索半径（公里）
                  <input v-model.number="activityRadiusKm" type="number" min="0.5" max="20" step="any" required>
                  <small>决定到访需求分配到哪些地点，默认 5 公里。</small>
                </label>
              </details>
              <p class="sd-note">平台为所选范围使用 {{form.grid_size}} 米网格。模型参数见「数据依据」。</p>
              <button class="sd-primary sd-full" :disabled="!canAnalyze">
                {{busy?'计算中…':'应用参数并计算'}}<Icon name="arrow" :size="16"/>
              </button>
            </fieldset>
          </form>
        </div>
      </section>
      <aside v-show="sidebarOpen" id="sd-sidebar" class="sd-sidebar">
        <div class="sd-sidebar-resize" role="separator" aria-label="调整分析面板宽度" aria-orientation="vertical"
             tabindex="0" :aria-valuenow="sidebarWidth" @pointerdown="startSidebarResize"
             @keydown.left.prevent="resizeSidebar(sidebarWidth + 20)" @keydown.right.prevent="resizeSidebar(sidebarWidth - 20)"></div>
        <div class="sd-tabs"><button v-for="t in tabs" :key="t.key" :class="{active:tab===t.key}" @click="tab=t.key">{{t.label}}</button></div><div class="sd-sidebar-scroll">
        <SupplyDemandAreaPanel v-if="showAreas && (tab==='overview' || (tab==='insights' && !selected && !selectedStation))"
          :name="activeArea?.properties.name" :stats="areaStats" :areas="areaRows" :selected-id="areaId"
          :busy="areaBusy" :error="areaError" :coverage="areaCoverage" :grid-size="result?.parameters.grid_size"
          :scope="areaBaseName" :task-scope="areaTaskName"
          @select="selectArea" @retry="refreshAreas" />
        <template v-if="tab==='overview' && !showAreas">
          <p v-if="regionalBusy" class="sd-note">
            正在加载分区域统计……
          </p>

          <p v-if="regionalError" class="sd-note">
            {{regionalError}}
          </p>

          <template v-if="regionalStats && metric==='status'">
            <section class="sd-section">
              <h2>{{regionalStats.name || '武汉全域'}}供需统计</h2>

              <dl class="sd-overview-strip">
                <div>
                  <dt>已知公共充电需求</dt>
                  <dd>{{number(regionalStats.demand,1)}} 次/天</dd>
                </div>
                <div>
                  <dt>已分配服务量</dt>
                  <dd>{{number(regionalStats.supply,1)}} 次/天</dd>
                </div>
                <div>
                  <dt>已确认未满足需求</dt>
                  <dd>{{number(regionalStats.unmet_demand,1)}} 次/天</dd>
                </div>
                <div>
                  <dt>有效需求满足率</dt>
                  <dd>{{regionalStats.ratio == null
                    ? '数据不足'
                    : number(regionalStats.ratio*100,2)+'%'}}</dd>
                </div>
                <div>
                  <dt>有效评价面积占比</dt>
                  <dd>{{regionalStats.evaluation_coverage == null
                    ? '数据不足'
                    : number(regionalStats.evaluation_coverage*100,2)+'%'}}</dd>
                </div>
                <div>
                  <dt>重点优化面积</dt>
                  <dd>{{number(regionalStats.priority_area_m2/1e6,2)}} km²</dd>
                </div>
              </dl>

              <p class="sd-note">
                基于武汉全域原有网格计算结果进行空间聚合。
              </p>

              <p v-if="districtId != null && !streetOptions.length"
                 class="sd-note">
                当前行政区缺少街道边界数据。
              </p>
            </section>
          </template>

          <template v-else>
            <section v-if="result?.network && metric!=='station_load'" class="sd-kpis sd-gap-kpis" aria-label="供需结果概览">
              <article class="sd-kpi sd-gap-card">
                <div class="sd-ring sd-gap-ring" :style="{'--progress':(serviceGap.areaPercent??0)+'%'}">
                  <strong>{{number(serviceGap.areaPercent,1)}}<small v-if="serviceGap.areaPercent!=null">%</small></strong>
                </div>
                <div class="sd-gap-copy">
                  <span>充电服务缺口面积占比</span>
                  <small>{{number(serviceGap.gapArea/1e6,2)}} / {{number(serviceGap.assessedArea/1e6,2)}} km² 可评价面积</small>
                </div>
              </article>
              <article class="sd-kpi sd-gap-card">
                <div class="sd-ring sd-gap-ring" :style="{'--progress':(serviceGap.demandPercent??0)+'%'}">
                  <strong>{{number(serviceGap.demandPercent,1)}}<small v-if="serviceGap.demandPercent!=null">%</small></strong>
                </div>
                <div class="sd-gap-copy">
                  <span>未满足需求占比</span>
                  <small>{{number(serviceGap.unmetDemand,1)}} / {{number(serviceGap.assessedDemand,1)}} 次/天可评价需求</small>
                </div>
              </article>
              <article class="sd-kpi">
                <span>路网接入待核查</span>
                <strong>{{number(serviceGap.uncheckedGrids)}}<em>格</em></strong>
                <small>已估需求 {{number(serviceGap.uncheckedDemand,1)}} 次/天，单独统计</small>
              </article>
            </section>
            <section v-else class="sd-kpis" aria-label="分析概览">
              <article v-if="metric==='station_load'" class="sd-kpi">
                <span>情景容量占用率至少 90%</span>
                <strong>{{number(stationLoads.highCount)}}<em> / {{number(stationLoads.connectedCount)}} 站</em></strong>
                <small>占已接入路网的候选站，含区外</small>
              </article><article v-else class="sd-kpi sd-score"><div class="sd-ring" :style="{'--progress':`${priorityPercent||0}%`}"><strong>{{number(priorityPercent)}}<small>%</small></strong></div><div><span>重点缺口面积占比</span><b>{{priorityPercent==null?'等待分析':priorityPercent>30?'关注服务缺口':'持续优化布局'}}</b><small>{{result?.water_mask?'水域不参与供需评价':'基于当前参数的估算'}}</small></div></article><article class="sd-kpi"><span>区域人口 <Icon name="people"/></span><strong>{{compact(stats.population_in_grids)}}</strong><small>{{populationMode==='raster'?'WorldPop · 网格内人口估计':'建筑模式无区域人口汇总'}}</small></article><article class="sd-kpi"><span>筛选站点 <Icon name="bolt"/></span><strong>{{number(stats.selected_station_count)}}<em>站</em></strong><small>{{result?.district.id===0?'武汉全域候选站':'含区界外 '+(result?.network?.competition_buffer_m||1000)/1000+' 公里'}}</small></article><article v-if="metric==='station_load'" class="sd-kpi"><span>站点合计分配量</span><strong>{{number(stationLoads.total,1)}}</strong><small>次/天 · {{result?.district.id===0?'武汉全域需求':'含区外需求'}}</small></article><article v-else class="sd-kpi"><span>优先关注网格 <Icon name="target"/></span><strong>{{result?number(priorityCount):'—'}}<em>个</em></strong><small>高需求且供给不足</small></article><article class="sd-kpi"><span>优先区域人口 <Icon name="people"/></span><strong>{{compact(stats.priority_population)}}</strong><small>高需求缺口网格内人口</small></article></section>
            <dl v-if="result?.network && metric!=='station_load'" class="sd-overview-strip" aria-label="供需概览补充指标">
              <div><dt>可评价网格</dt><dd>{{number(serviceGap.assessedGrids)}} 格</dd></div>
              <div><dt>覆盖盲区</dt><dd>{{number(serviceGap.blindGrids)}} 格</dd></div>
              <div><dt>容量缺口</dt><dd>{{number(serviceGap.capacityGapGrids)}} 格</dd></div>
              <div><dt>{{result.district.id===0?'候选充电站':'候选站（含区外缓冲区）'}}</dt><dd>{{number(stats.selected_station_count)}} 站</dd></div>
            </dl>
          </template>
        </template>
        <template v-else-if="tab==='insights'">
          <section v-if="metric==='station_load'" class="sd-section sd-station-panel">
            <p class="sd-note">当前情景为 {{number(result?.network?.drive_time_minutes,1)}} 分钟，{{number(result?.capacity_per_station_day,1)}} 次/站/天。</p>
            <div v-if="selectedStation" class="sd-station-card">
              <div class="sd-section-title">
                <h2>{{selectedStation.name || '未命名站点'}}</h2>
                <button type="button" class="sd-icon-button" aria-label="关闭站点详情" @click="selectStation(null)"><Icon name="close" :size="16"/></button>
              </div>
              <dl>
                <dt>模型分配次数</dt><dd>{{number(selectedStation.allocated_sessions,1)}} 次/天</dd>
                <dt>情景容量</dt><dd>{{number(selectedStation.capacity,1)}} 次/天</dd>
                <dt>容量占用率</dt><dd>{{selectedStation.road_connected && selectedStation.capacity>0 ? number(100 * selectedStation.allocated_sessions / selectedStation.capacity,1)+'%' : '路网未接入'}}</dd>
                <dt>剩余情景容量</dt><dd>{{selectedStation.road_connected ? number(Math.max(0, selectedStation.capacity - selectedStation.allocated_sessions),1)+' 次/天' : '—'}}</dd>
              </dl>
            </div>
            <h2>分配量最高的 8 座候选站</h2>
            <p class="sd-note">{{result?.district.id===0?'分配量为武汉全域模型估算。':'分配量为模型估算，包含区界外参与竞争的需求。'}}</p>
            <button v-for="station in stationLoads.top" :key="station.id" type="button"
              class="sd-text-button sd-station-row" @click="locateStation(station)">
              <span>{{station.name || '未命名站点'}}</span><strong>{{number(station.allocated_sessions,1)}} 次/天</strong>
            </button>
            <p v-if="!stationLoads.top.length" class="sd-note">当前情景下没有站点获分配。</p>
          </section>
          <section v-if="!showAreas && metric==='status' && areas.length" class="sd-section">
            <h2>片区供需 · 按缺口排序</h2>
            <p class="sd-note">约 3 km 见方，按可评估网格汇总。点击片区定位，单位为次/天。</p>
            <div class="area-list">
              <div><span>片区编号</span><span>需求</span><span>已满足</span><span>缺口</span></div>
              <button v-for="a in areas.slice(0, areaLimit)" :key="a.id" @click="focusArea(a)">
                <span>{{a.id}}</span><span>{{number(a.demand,1)}}</span><span>{{number(a.demand-a.gap,1)}}</span><span>{{number(a.gap,1)}}</span>
              </button>
              <button v-if="areas.length > areaLimit" type="button" @click="areaLimit += listPageSize">显示更多片区</button>
            </div>
          </section>
          <section v-if="!showAreas && metric==='status' && result?.network" class="sd-section sd-network-screen">
            <h2>服务缺口与待核查网格</h2>
            <div v-for="group in screeningGroups" :key="group.status" class="sd-network-group">
              <span class="sd-network-dot" :style="group.swatch"></span>{{group.label}} · {{number(group.grids.length)}} 格
              <p v-if="group.grids.length" class="sd-network-amount">{{group.amountLabel}} {{number(group.total,1)}} 次/天</p>
              <details v-if="group.grids.length" :key="result.task_id"
                       @toggle="screeningLimits[group.status] = $event.target.open ? listPageSize : 0">
                <summary>查看网格</summary>
                <button v-for="grid in group.grids.slice(0, screeningLimits[group.status] || 0)" :key="grid.properties.id" type="button" class="sd-text-button" @click="chooseRow(grid)">
                  <span>{{grid.properties.id}}</span><span>{{number(grid.properties[group.amountKey],1)}} 次/天</span>
                </button>
                <button v-if="screeningLimits[group.status] && group.grids.length > screeningLimits[group.status]"
                        type="button" class="sd-text-button" @click="screeningLimits[group.status] += listPageSize">显示更多网格</button>
              </details>
            </div>
          </section>
          <section v-if="selected" class="sd-selection"><div class="sd-section-title"><h2>网格 {{selected.id}}</h2><button class="sd-icon-button" @click="selected=null;selectionSource.clear()"><Icon name="close" :size="16"/></button></div><span class="sd-status" :style="{background:colors[selected.service_status||selected.status]+'44'}">{{(metric==='status' && balanceLevels[balanceLevel(selected)]?.label)||networkLabels[selected.service_status]||labels[selected.status]}}</span><p v-if="selected.status==='water'" class="sd-note">纯水域网格，不计算需求、供给或供需比，不列入优先区域。</p><dl v-else><dt>{{result?.network?'情景需求满足率':'供需比'}}</dt><dd>{{result?.network && selected.ratio!=null?number(100*selected.ratio,1)+'%':number(selected.ratio,2)}}</dd><dt>公共充电需求</dt><dd>{{number(selected.demand,1)}} 次/天</dd><dt v-if="selected.total_resident_demand!=null">居民总需求</dt><dd v-if="selected.total_resident_demand!=null">{{number(selected.total_resident_demand,1)}} 次/天</dd><dt>{{result?.network?'已分配服务量':'潜在理论供给'}}</dt><dd>{{number(selected.supply,1)}} 次/天</dd><template v-if="result?.network"><dt>未满足需求</dt><dd>{{number(selected.unmet_demand,1)}} 次/天</dd></template><dt>{{result?.classification?'本格居民人口':'1km圈内人口（旧）'}}</dt><dd>{{number(selected.estimated_population)}} 人</dd><dt v-if="result?.classification">标准网格需求密度</dt><dd v-if="result?.classification">{{number(selected.demand_density,2)}} 次/km²/天</dd><dt>网格人口</dt><dd>{{number(selected.grid_population)}} 人</dd><dt>可达站点</dt><dd>{{number(selected.station_count)}} 站</dd><template v-if="result?.network"><dt>最近可达站驾车时间</dt><dd>{{number(selected.nearest_station_minutes,1)}} 分钟</dd></template><template v-else><dt>最近可达站距离</dt><dd>{{number(selected.nearest_station_m)}} m</dd><dt>理论容量总和</dt><dd>{{number(selected.capacity_total)}} 次/天</dd></template><dt>参评陆地面积</dt><dd>{{number(selected.area_m2/10000,2)}} 公顷</dd><dt>排除水域面积</dt><dd>{{number(selected.water_area_m2/10000,2)}} 公顷</dd></dl></section>
          <section v-if="selected && result?.network && selected.status!=='water'" class="sd-section">
            <h2>充电站分配明细</h2>
            <p v-if="selected.station_allocations===undefined" class="sd-note">此结果生成时尚未保存站点分配明细，重新运行分析即可查看。</p>
            <p v-else-if="selected.station_allocations===null" class="sd-note">需先确认路网接入或需求数据，才能评价本格分配。</p>
            <template v-else>
              <p v-if="selected.station_count>0" class="sd-note">分配后仍有余量的可达站 {{number(selected.stations_with_remaining_capacity)}} / {{number(selected.station_count)}} 座。余量按站点的全部已分配需求计算。</p>
              <p v-if="!selectedAllocations.length" class="sd-note">{{selected.station_count===0?'阈值内没有可达候选站。':'本格未获得充电服务分配。'}}</p>
              <ul v-else class="sd-allocation-list">
                <li v-for="allocation in selectedAllocations" :key="allocation.station_id">
                  <button v-if="allocation.station" type="button" class="sd-text-button" @click="locateStation(allocation.station)">
                    <span>{{allocation.station.name || '未命名候选站'}}</span><span>地图定位</span>
                  </button>
                  <strong v-else>候选站 {{allocation.station_id}}</strong>
                  <p class="sd-note">驾车 {{number(allocation.minutes,2)}} 分钟 · 分给本格 {{number(allocation.sessions,2)}} 次/天 · 站点余量 {{number(allocation.remaining,2)}} 次/天</p>
                </li>
              </ul>
            </template>
          </section>
          <section v-if="selected?.residential" class="sd-section"><h2>本格住宅属性</h2><dl><dt>小区数 / 仅定位点</dt><dd>{{selected.residential.community_count}} / {{selected.residential.point_only_count}}</dd><dt>住宅用地覆盖率</dt><dd>{{number(selected.residential.residential_land_coverage*100,1)}}%</dd><dt>已知有效户数</dt><dd>{{number(selected.residential.household_count_known)}} 户</dd><dt>户数属性覆盖率</dt><dd>{{number(selected.residential.household_count_coverage==null?null:selected.residential.household_count_coverage*100,1)}}%</dd><dt>已知有效停车位</dt><dd>{{number(selected.residential.parking_count_known)}} 个</dd><dt>停车位属性覆盖率</dt><dd>{{number(selected.residential.parking_count_coverage==null?null:selected.residential.parking_count_coverage*100,1)}}%</dd><dt>建成年份范围</dt><dd>{{selected.residential.built_year_range?.join('—')||'—'}}</dd><dt>有质量标记的小区</dt><dd>{{selected.residential.flagged_community_count}}</dd></dl><p class="sd-note">合计仅含有效已知属性，不代表全部规模；停车位不是充电桩。</p><details><summary>查看本格小区（{{gridCommunities.length}}）</summary><p v-for="c in gridCommunities" :key="c.id" class="sd-note">{{c.name}} · {{c.built_year||'年份未知'}} · {{c.spatial_type}} · {{c.match_confidence}}<br>质量标记：{{c.quality_flags?.join('、')||'无记录'}}</p></details></section><section v-if="selectedCommunity" class="sd-section"><h2>{{selectedCommunity.name}}</h2><p class="sd-note">{{selectedCommunity.built_year||'年份未知'}} · 匹配可信度 {{selectedCommunity.match_confidence}}<br>记录户数 {{number(selectedCommunity.household_count)}}；停车位 {{number(selectedCommunity.parking_count)}}<br>质量标记：{{selectedCommunity.quality_flags?.join('、')||'无记录'}}</p></section><ActivityDemandEvidence v-if="selected" :result="result" :selected="selected"/><section v-if="weakServiceRanking.length && !result?.network" class="sd-section"><h2>低需求基本服务核查</h2><p class="sd-caption">{{result?.network?'先查看驾车时间阈值内没有候选站的网格，再按最近站时间排序。':'先查看1公里内无候选站的网格，再按最近站点距离排序。'}}</p><button v-for="f in weakServiceRanking" :key="f.properties.id" class="sd-text-button" @click="chooseRow(f)"><span>{{f.properties.id}} · {{number(f.properties.demand,2)}}次/天</span><span>{{result?.network?(f.properties.nearest_station_minutes==null?'阈值内无站':number(f.properties.nearest_station_minutes,1)+' 分钟'):(f.properties.nearest_station_m==null?'1公里内无站':number(f.properties.nearest_station_m)+'m')}}</span></button></section><section v-if="metric!=='station_load'" class="sd-section"><div class="sd-section-title"><h2>优先关注区域</h2><span>{{result?.classification?'按潜在缺口量排序':'旧版供需比排序'}}</span></div><p class="sd-caption">重点展示高需求且供给不足的网格</p><div class="sd-ranking-head"><span>网格编号</span><span>{{result?.network?'满足率':'供需比'}}</span><span>网格人口</span></div><button v-for="(f,i) in ranking" :key="f.properties.id" class="sd-rank-row" @click="chooseRow(f)"><span><small>{{i+1}}</small>{{f.properties.id}}</span><b>{{result?.network?number(f.properties.ratio*100,1)+'%':number(f.properties.ratio,2)}}</b><span>{{number(f.properties.grid_population)}}</span></button><p v-if="!ranking.length" class="sd-note">{{result?'当前阈值与容量假设下未识别到高需求供给缺口。':'运行分析后查看优先区域。'}}</p><button class="sd-text-button" :disabled="!result" @click="download">导出全部网格数据<Icon name="arrow" :size="15"/></button></section>
          <section v-if="metric!=='station_load'" class="sd-section"><h2>关键发现</h2><div class="sd-insight"><span class="sd-insight-icon warm-bg"><Icon name="target"/></span><div><b>{{result?`${priorityCount} 个网格需要优先关注`:'识别充电服务缺口'}}</b><p>高需求缺口占参评陆地 {{number(priorityPercent,1)}}%，用于优先核查。</p></div></div><div v-if="result?.classification" class="sd-insight"><span class="sd-insight-icon"><Icon name="info"/></span><div><b>{{stats.low_demand_shortage_count}} 个低需求服务缺口网格</b><p>需求密度用于重点排序，地图仍显示低需求覆盖盲区。</p></div></div><div v-if="result?.water_mask" class="sd-insight"><span class="sd-insight-icon"><Icon name="layers"/></span><div><b>已排除 {{stats.excluded_water_grid_count}} 个纯水域网格</b><p>水域 {{number(stats.water_area_m2/1e6,2)}} km² 不计入不足面积。{{result?.network?'跨江路线沿本地路网计算。':'本任务采用旧版直线距离。'}}</p></div></div><div class="sd-insight"><span class="sd-insight-icon"><Icon name="people"/></span><div><b>{{populationMode==='raster'?'人口栅格已接入模型':'当前使用建筑人口代理'}}</b><p>{{populationMode==='raster'?'人口提供需求来源；活动模式按目的地POI重新分配到访份额，原居民模式保留本网格需求。':'建筑覆盖与分类标签会影响估算结果。'}}</p></div></div><div class="sd-insight"><span class="sd-insight-icon"><Icon name="bolt"/></span><div><b>{{result?.network?'站点容量由区内外网格共享':'供给采用理论服务能力'}}</b><p>单站 {{result?.capacity_per_station_day||'—'}} 次/天。公共开放性与实际设施配置仍待核验。</p></div></div></section><div class="sd-explore"><Icon name="chart" :size="30"/><h3>让结论经得起比较</h3><p>调整容量或网格尺度，检查供需格局是否稳定。</p><button @click="settings=true">调整分析情景<Icon name="arrow" :size="15"/></button></div>
        </template>
        <template v-else-if="tab==='evidence'"><ActivityDemandEvidence :result="result"/><section class="sd-section"><span class="sd-source-badge"><Icon name="check" :size="14"/>{{populationMode==='raster'?'已入库 · PostGIS Raster':'建筑代理模式'}}</span><h2>人口数据</h2><p class="sd-source-name">{{activeSource?.filename||(populationMode==='building'?'本次未使用人口栅格':'尚未导入人口栅格')}}</p><dl><dt>坐标系</dt><dd>WGS84</dd><dt>参考年份</dt><dd>{{activeSource?.metadata.year||'—'}}</dd><dt>像元单位</dt><dd>人 / 像元</dd><dt>有效像元</dt><dd>{{number(activeSource?.metadata.valid_pixels)}}</dd><dt>全文件人口合计</dt><dd>{{compact(activeSource?.metadata.population_sum)}}</dd></dl><p class="sd-note">{{activeSource?.metadata.tags?.SOURCE}}</p><p class="sd-note">人口为模型估计值，非实时人口。NoData保留为缺失，有效零人口保留为零。</p></section><section class="sd-section"><h2>住宅数据与情景</h2><p class="sd-note">{{result?.residential_context?.available?'已接入住宅用地与小区属性':'本任务无住宅数据'}}；区域小区 {{number(result?.residential_context?.community_count)}} 个；未归入陆地网格 {{number(result?.residential_context?.unassigned_community_count)}} 个。小区属性不与栅格人口相加。</p><p class="sd-note">本次内部充电分担 {{number((result?.parameters.internal_charging_share||0)*100)}}%；单站容量 {{number(result?.capacity_per_station_day)}} 次/站/天，研究假设，非实际运营数据。</p></section><section class="sd-section"><h2>模型与假设</h2><dl v-if="result">
          <dt>需求模式</dt><dd>{{result.activity_model?'居民＋POI活动分配':'居民需求'}}</dd>
          <dt>网格尺寸</dt><dd>{{number(result.parameters.grid_size)}} 米</dd>
          <dt>人均新能源车</dt><dd>{{number(result.parameters.ev_per_person,4)}} 辆/人</dd>
          <dt>每车日均充电次数</dt><dd>{{number(result.parameters.charges_per_vehicle_day,3)}} 次/辆/天</dd>
          <dt v-if="result.activity_model">距离衰减指数</dt><dd v-if="result.activity_model">{{number(result.parameters.activity_distance_beta,2)}}</dd>
          <dt v-if="result.classification">高需求分界</dt><dd v-if="result.classification">{{number(result.classification.high_demand_threshold_per_km2,2)}} 次/km²/天</dd>
          <dt v-if="populationMode==='building'">建筑占地人口系数</dt><dd v-if="populationMode==='building'">{{number(result.parameters.persons_per_footprint_m2,4)}} 人/m²</dd>
        </dl><p v-for="w in result?.warnings||[]" :key="w" class="sd-evidence-item">{{w}}</p><p v-if="!result" class="sd-note">运行分析后显示本次计算说明。</p></section><section v-if="result" class="sd-section"><h2>结果追溯</h2><p class="sd-note">{{result.model_version}}</p><code>{{result.task_id}}</code><p class="sd-note">{{new Date(result.created_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}}</p><button class="sd-secondary sd-full" @click="download"><Icon name="download" :size="16"/>导出结果与参数</button></section></template>
        <template v-else-if="tab==='layers'"><section class="sd-section"><h2>地图图层</h2><label class="sd-toggle"><span><Icon name="layers"/>天地图底图与注记</span><input v-model="showBasemap" type="checkbox" @change="toggleBasemap"></label><label class="sd-toggle"><span><Icon name="layers"/>住宅用地与小区点（紫色）</span><input v-model="showResidential" type="checkbox" @change="residentialLayer.setVisible(showResidential)"></label><label class="sd-toggle"><span><Icon name="grid"/>供需分析网格</span><input v-model="showGrid" type="checkbox" @change="layer.setVisible(showGrid)"></label><label class="sd-opacity">图层不透明度<b>{{Math.round(opacity*100)}}%</b><input v-model.number="opacity" type="range" min="0" max="1" step="0.05" @input="layer.setOpacity(opacity)"></label><label class="sd-toggle"><span><Icon name="bolt"/>筛选充电站</span><input v-model="showStations" type="checkbox" @change="stationLayer.setVisible(showStations)"></label><label class="sd-toggle"><span><Icon name="layers"/>本地道路与水系</span><input v-model="showContext" type="checkbox" @change="toggleContext"></label><label v-if="result?.water_mask" class="sd-toggle"><span><Icon name="layers"/>水域排除范围</span><input v-model="showWater" type="checkbox" @change="waterLayer.setVisible(showWater)"></label><p class="sd-note">底图与地名注记由天地图提供，分析图层来自平台空间数据库。地图以 WGS84 显示，距离与面积采用米制投影计算。</p></section><section class="sd-section"><h2>专题地图</h2><button v-for="m in metrics" :key="m.key" class="sd-metric-option" :class="{active:metric===m.key}" @click="selectMetric(m.key)"><Icon name="layers" :size="17"/>{{m.label}}<Icon v-if="metric===m.key" name="check" :size="16"/></button></section></template>
      </div><footer class="sd-sidebar-footer"><i class="sd-live"></i>{{populationMode==='raster'?'人口栅格驱动':'建筑代理估算'}}<span>需求模式 · {{result?.activity_model?'活动分配 v1':result?.residential_context?'v5':result?.classification?'v4':result?.water_mask?'v3':'v2'}}</span></footer></aside>
    </div>
  </div>
</div>
</template>

<style scoped>
.sd-workspace{--ink:var(--workspace-text);--muted:var(--workspace-text-soft);--line:var(--workspace-line);display:flex;height:100dvh;min-height:0;background:var(--workspace-bg);color:var(--ink);color-scheme:dark;font-family:'Segoe UI','Microsoft YaHei',sans-serif;font-size:13px}.sd-workspace *{box-sizing:border-box}.sd-workspace button,.sd-workspace select,.sd-workspace input{font:inherit}.sd-workspace button{cursor:pointer}.sd-workspace button:disabled{opacity:.5;cursor:default}.sd-rail{width:58px;flex-shrink:0;background:var(--workspace-bg);color:var(--workspace-text-soft);display:flex;align-items:center;flex-direction:column;padding:12px 5px;gap:6px;overflow:auto}.sd-rail>button{border:0;background:transparent;color:inherit;width:46px;min-height:48px;flex-shrink:0;border-radius:9px;display:flex;gap:7px;flex-direction:column;align-items:center;justify-content:center;font-size:10px;letter-spacing:1px}.sd-rail>button.active,.sd-rail>button:hover{background:var(--workspace-accent-soft);color:var(--workspace-accent)}.sd-body{display:flex;flex-direction:column;min-width:0;flex:1}.sd-header{min-height:54px;flex-shrink:0;background:var(--workspace-surface);display:flex;align-items:center;justify-content:space-between;gap:12px;padding:7px 16px;border-bottom:1px solid var(--line)}.sd-actions{display:flex;gap:10px;align-items:center}.sd-region{display:flex;align-items:center;gap:7px;border:1px solid var(--line);padding:0 10px;border-radius:7px;height:37px;color:var(--workspace-accent)}.sd-region select{border:0;background:var(--workspace-surface);color:var(--ink);max-width:135px}.sd-primary,.sd-secondary{display:inline-flex;align-items:center;justify-content:center;gap:7px;border-radius:6px;padding:10px 14px;font-size:11px;white-space:nowrap}.sd-primary{background:var(--workspace-accent);color:var(--workspace-bg);border:1px solid var(--workspace-accent);box-shadow:0 3px 5px rgb(0 0 0 / 15%)}.sd-primary:hover{background:#72dbe5}.sd-secondary{background:var(--workspace-surface);color:var(--workspace-text-soft);border:1px solid var(--workspace-line)}.sd-primary span{display:flex}.sd-kpi{background:var(--workspace-surface);border:1px solid var(--workspace-line);border-radius:9px;box-shadow:0 2px 3px rgb(0 0 0 / 8%);min-height:106px;padding:16px 19px;display:flex;flex-direction:column;justify-content:center;gap:7px;min-width:0}.sd-kpi>span{display:flex;justify-content:space-between;align-items:center;font-size:11px;font-weight:600;color:var(--workspace-text-soft)}.sd-kpi>span svg{color:var(--workspace-accent)}.sd-kpi>strong{font-size:29px;font-weight:650;letter-spacing:-1px;line-height:1}.sd-kpi em{font-size:11px;font-weight:400;font-style:normal;margin-left:5px;color:var(--workspace-text-soft)}.sd-kpi small{color:var(--workspace-text-soft);font-size:10px}.sd-score{flex-direction:row;gap:14px;align-items:center;justify-content:flex-start;padding-left:15px}.sd-score>div:last-child{display:flex;flex-direction:column;gap:7px}.sd-score span{font-size:10px;white-space:nowrap}.sd-score b{font-size:12px;color:var(--workspace-orange)}.sd-ring{width:62px;height:62px;flex-shrink:0;border-radius:50%;padding:5px;background:conic-gradient(var(--workspace-orange) var(--progress),var(--workspace-green) 0);display:grid;place-items:center}.sd-ring strong{display:flex;align-items:baseline;justify-content:center;width:52px;height:52px;line-height:52px;background:var(--workspace-surface);border-radius:50%;font-size:23px;font-weight:600;letter-spacing:-1px}.sd-ring small{font-size:10px;margin-left:2px}.sd-content{display:grid;grid-template-columns:minmax(0,1fr) 322px;min-height:0;flex:1;border-top:1px solid var(--line)}.sd-map-panel{position:relative;min-height:0;overflow:hidden;border-right:1px solid var(--workspace-line);background:#dfe5e8}.sd-map{position:absolute;inset:0;background:radial-gradient(ellipse at 40% 40%,#eef2f3,#dfe5e8)}.sd-map-title{position:absolute;top:17px;left:18px;display:flex;align-items:center;gap:8px;padding:10px 13px;background:rgb(13 25 36 / 95%);border:1px solid var(--workspace-line);border-radius:7px;box-shadow:0 2px 12px rgb(0 0 0 / 16%);font-size:11px;color:var(--workspace-text-soft);max-width:calc(100% - 80px)}.sd-live{display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--workspace-green);flex-shrink:0}.sd-map-title>span{height:13px;width:1px;background:var(--workspace-line);margin:0 3px}.sd-legend{position:absolute;left:14px;top:60px;padding:9px 10px;background:rgb(13 25 36 / 96%);box-shadow:0 4px 20px rgb(0 0 0 / 20%);border:1px solid var(--workspace-line);border-radius:8px;width:184px;max-height:calc(100% - 90px);overflow:auto}.sd-legend summary{font-size:11px;font-weight:650;cursor:pointer}.sd-legend:not([open]){width:max-content;max-width:184px}.sd-legend>div{font-size:10px;margin:6px 0;color:var(--workspace-text-soft);display:flex;align-items:center;gap:7px}.sd-legend>div span{font-size:9px;color:var(--workspace-text-soft);margin-left:auto}.sd-legend i{width:10px;height:10px;display:inline-block;border-radius:2px;flex-shrink:0}.sd-gradient{height:8px;border-radius:3px;background:linear-gradient(90deg,#e0efe4,#226f5a)}.sd-fit{position:absolute;right:17px;top:17px;width:35px;height:35px;border:1px solid var(--workspace-line);border-radius:7px;background:var(--workspace-surface);color:var(--workspace-accent);display:grid;place-items:center}.sd-map-footer{position:absolute;bottom:14px;left:18px;right:17px;display:flex;justify-content:space-between;gap:10px;align-items:center;pointer-events:none}.sd-map-footer>span{font-size:9px;color:var(--workspace-text-soft);background:rgb(13 25 36 / 91%);padding:7px 9px;border-radius:5px}.sd-segments{display:flex;background:rgb(13 25 36 / 96%);border:1px solid var(--workspace-line);border-radius:7px;padding:4px;box-shadow:0 2px 12px rgb(0 0 0 / 18%);pointer-events:auto}.sd-segments button{border:0;background:transparent;padding:8px 14px;font-size:10px;color:var(--workspace-text-soft);border-radius:4px}.sd-segments button.active{background:var(--workspace-accent-soft);color:var(--workspace-accent);font-weight:650}.sd-map-panel :deep(.ol-zoom){left:auto;right:17px;top:66px;background:var(--workspace-surface);border:1px solid var(--workspace-line);border-radius:6px;padding:3px}.sd-map-panel :deep(.ol-zoom button){background:var(--workspace-surface);color:var(--workspace-accent);font-size:18px;font-weight:400;width:28px;height:28px}.sd-map-panel :deep(.ol-rotate){top:140px;right:17px}.sd-sidebar{background:var(--workspace-bg-raised);display:flex;flex-direction:column;min-height:0;min-width:0}.sd-tabs{display:flex;justify-content:space-around;border-bottom:1px solid var(--line);padding:0 14px;height:48px;flex-shrink:0}.sd-tabs button{background:none;border:0;border-bottom:2px solid transparent;font-size:10px;letter-spacing:1px;padding:0 9px;color:var(--workspace-text-soft)}.sd-tabs button.active{border-color:var(--workspace-accent);color:var(--workspace-accent);font-weight:700}.sd-sidebar-scroll{overflow:auto;flex:1;padding:0 15px 15px;scrollbar-width:thin;scrollbar-color:var(--workspace-line) transparent}.sd-section{padding:20px 0 15px;border-bottom:1px solid var(--line)}.sd-section h2,.sd-selection h2{font-size:12px;margin:0 0 8px;font-weight:650}.sd-section-title{display:flex;justify-content:space-between;align-items:baseline;gap:8px}.sd-section-title>span{font-size:9px;color:var(--workspace-text-soft)}.sd-caption{font-size:10px;color:var(--workspace-text-soft);line-height:1.7;margin:0 0 12px}.sd-ranking-head{display:grid;grid-template-columns:1.25fr .7fr .8fr;font-size:9px;align-items:center;padding:7px 0;color:var(--workspace-text-soft);border-bottom:1px solid var(--line)}.sd-ranking-head span:not(:first-child){text-align:right}.sd-rank-row{display:grid;grid-template-columns:1.25fr .7fr .8fr;align-items:center;width:100%;padding:12px 0;border:0;border-bottom:1px solid var(--workspace-line);background:transparent;color:var(--workspace-text-soft);font-size:10px;text-align:left}.sd-rank-row:hover{background:var(--workspace-surface-soft)}.sd-rank-row>span:first-child{display:flex;align-items:center;gap:9px}.sd-rank-row small{color:var(--workspace-text-soft);font-size:9px;width:8px}.sd-rank-row b{justify-self:end;padding:4px 8px;border-radius:4px;color:var(--workspace-red);background:rgb(221 117 108 / 12%);font-weight:600}.sd-rank-row>span:last-child{text-align:right}.sd-text-button{border:1px solid var(--workspace-line);background:var(--workspace-surface);padding:9px 10px;color:var(--workspace-text-soft);display:flex;align-items:center;justify-content:space-between;width:100%;margin-top:10px;border-radius:5px;font-size:10px}.sd-insight{display:flex;gap:10px;margin:15px 0}.sd-insight-icon{color:var(--workspace-accent);background:var(--workspace-accent-soft);width:29px;height:29px;border-radius:50%;display:grid;place-items:center;flex-shrink:0}.sd-insight-icon svg{width:15px;height:15px}.sd-insight-icon.warm-bg{background:rgb(231 160 75 / 12%);color:var(--workspace-orange)}.sd-insight b{font-size:10px;font-weight:650}.sd-insight p{font-size:10px;color:var(--workspace-text-soft);line-height:1.8;margin:4px 0 0}.sd-explore{position:relative;background:linear-gradient(120deg,var(--workspace-surface-soft),var(--workspace-surface-soft));border:1px solid var(--workspace-line);border-radius:7px;padding:16px;margin-top:17px}.sd-explore>svg{position:absolute;right:15px;top:21px;color:var(--workspace-accent)}.sd-explore h3{font-size:12px;margin:0 0 8px}.sd-explore p{font-size:10px;color:var(--workspace-text-soft);max-width:190px;line-height:1.7}.sd-explore button{display:flex;align-items:center;gap:15px;border:0;background:transparent;padding:5px 0;color:var(--workspace-accent);font-size:10px;font-weight:600}.sd-sidebar-footer{display:flex;gap:7px;align-items:center;border-top:1px solid var(--line);padding:12px 15px;font-size:9px;color:var(--workspace-text-soft)}.sd-sidebar-footer>span{margin-left:auto}.sd-selection{margin-top:15px;padding:14px;background:var(--workspace-surface-raised);border:1px solid var(--workspace-line);border-radius:7px}.sd-selection .sd-section-title{align-items:center}.sd-status{display:inline-block;padding:4px 7px;border-radius:4px;color:var(--workspace-text);font-size:10px;margin:3px 0 5px}dl{display:grid;grid-template-columns:1fr 1fr;gap:11px 5px;font-size:10px;margin:14px 0 4px}dt{color:var(--workspace-text-soft)}dd{margin:0;text-align:right;color:var(--workspace-text)}.sd-source-badge{display:inline-flex;align-items:center;gap:5px;background:var(--workspace-accent-soft);border:1px solid var(--workspace-line);border-radius:20px;padding:5px 9px;font-size:9px;color:var(--workspace-accent);margin-bottom:17px}.sd-source-name{font-size:11px;font-weight:600;color:var(--workspace-text-soft);word-break:break-all}.sd-note{font-size:10px;line-height:1.9;color:var(--workspace-text-soft);margin:12px 0}.sd-evidence-item{font-size:10px;line-height:1.9;color:var(--workspace-text-soft);padding-left:10px;border-left:2px solid var(--workspace-line);margin:15px 0}.sd-section code{display:block;font-size:9px;word-break:break-all;background:var(--workspace-surface-raised);color:var(--workspace-text-soft);padding:7px}.sd-toggle{display:flex;justify-content:space-between;align-items:center;padding:16px 0;border-bottom:1px solid var(--workspace-line);font-size:11px}.sd-toggle span{display:flex;align-items:center;gap:9px}.sd-toggle svg{color:var(--workspace-accent);width:17px}.sd-toggle input{accent-color:var(--workspace-accent);width:15px;height:15px}.sd-opacity{display:block;font-size:10px;color:var(--workspace-text-soft);padding:14px 0}.sd-opacity b{float:right;font-weight:500}.sd-opacity input{display:block;width:100%;margin-top:13px;accent-color:var(--workspace-accent)}.sd-metric-option{display:flex;align-items:center;gap:9px;width:100%;border:1px solid var(--workspace-line);background:var(--workspace-surface);border-radius:6px;padding:11px;margin:9px 0;color:var(--workspace-text-soft);font-size:11px}.sd-metric-option.active{border-color:var(--workspace-line-strong);background:var(--workspace-accent-soft);color:var(--workspace-accent)}.sd-metric-option svg:last-child{margin-left:auto}.sd-settings{position:absolute;top:0;left:0;bottom:0;width:325px;max-width:100%;background:rgb(13 25 36 / 98%);backdrop-filter:blur(12px);z-index:5;border-right:1px solid var(--workspace-line);box-shadow:10px 0 35px rgb(0 0 0 / 28%);overflow:auto;padding:23px}.sd-panel-heading{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}.sd-panel-heading small{font-size:8px;letter-spacing:2px;color:var(--workspace-text-soft)}.sd-panel-heading h2{font-size:19px;font-weight:550;margin:7px 0;color:var(--workspace-text)}.sd-icon-button{border:0;background:transparent;color:var(--workspace-text-soft);padding:3px;display:grid;place-items:center}.sd-settings fieldset{padding:0;margin:0;border:0}.sd-settings label{display:block;font-size:10px;color:var(--workspace-text-soft);margin:17px 0}.sd-settings select,.sd-settings input{display:block;width:100%;border:1px solid var(--workspace-line);background:var(--workspace-surface);padding:10px 8px;border-radius:5px;margin-top:8px;color:var(--workspace-text);font-size:11px;outline-color:var(--workspace-accent)}.sd-settings label small{font-size:8px;color:var(--workspace-text-soft);display:block;margin-top:6px}.sd-field-pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.sd-full{width:100%}.sd-loading,.sd-empty{position:absolute;inset:0;background:rgb(7 16 24 / 86%);backdrop-filter:blur(3px);z-index:3;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:13px;color:var(--workspace-accent)}.sd-loading small{color:var(--workspace-text-soft);font-size:11px}.sd-loading strong,.sd-empty strong{font-weight:500;letter-spacing:2px}.sd-empty{inset:35% 10%;background:rgb(13 25 36 / 94%);border:1px solid var(--workspace-line);border-radius:12px;box-shadow:0 15px 50px rgb(0 0 0 / 22%);padding:25px;height:210px;z-index:2}.sd-empty p{font-size:11px;color:var(--workspace-text-soft);text-align:center}.sd-alert{display:flex;align-items:center;gap:8px;background:rgb(221 117 108 / 14%);color:#f3a69d;padding:9px 22px;font-size:11px}.sd-alert button{margin-left:auto;background:none;border:0;color:inherit;font-size:20px}.sd-dirty{background:rgb(231 160 75 / 14%);color:#edb878;padding:7px 22px;font-size:10px}.sd-spin{animation:sd-rotate 1.8s linear infinite;display:inline-flex}@keyframes sd-rotate{to{transform:rotate(360deg)}}@media(min-width:1600px){.sd-content{grid-template-columns:minmax(0,1fr) 360px}.sd-kpi{min-height:115px}.sd-sidebar-scroll{padding:0 21px 18px}.sd-section{padding:23px 0 18px}.sd-rank-row{padding:15px 0}}@media(max-width:1150px){.sd-kpi{padding:13px;min-height:96px}.sd-content{grid-template-columns:minmax(0,1fr) 290px}.sd-kpi>strong{font-size:26px}.sd-score{gap:9px}.sd-ring{width:54px;height:54px}.sd-ring strong{width:44px;height:44px;line-height:44px;font-size:20px}.sd-map-footer{align-items:flex-start;flex-direction:column}.sd-kpi small{font-size:9px}}@media(max-width:850px){.sd-workspace{height:auto;min-height:100vh}.sd-rail{width:54px;padding:18px 3px}.sd-rail>button{width:46px}.sd-body{min-height:100vh}.sd-header{flex-wrap:wrap;padding:8px 10px}.sd-actions{gap:6px}.sd-content{grid-template-columns:1fr}.sd-map-panel{height:67dvh;min-height:330px}.sd-sidebar{min-height:0}.sd-sidebar-scroll{overflow:visible}.sd-legend{width:164px;left:12px}.sd-map-title{left:12px;font-size:10px}.sd-actions button{font-size:10px;padding:8px 10px}.sd-region{height:33px}.sd-settings{width:300px}.sd-kpi>strong{font-size:24px}.sd-kpi small{font-size:9px}}

.sd-network-screen h2{margin-bottom:12px}
.sd-network-group+.sd-network-group{margin-top:14px;padding-top:12px;border-top:1px solid var(--workspace-line)}
.sd-network-focus strong{margin-left:auto;white-space:nowrap}
.sd-network-dot{display:inline-block;margin-right:4px;width:10px;height:10px;border-radius:2px;flex:none}
.sd-network-amount{margin:6px 0;font-size:12px;color:var(--workspace-text);font-weight:600}
.sd-network-group details{font-size:12px;color:var(--workspace-text-soft)}
.sd-network-group summary{cursor:pointer}
.sd-network-group details .sd-text-button{margin-top:4px}
.sd-map-views{display:flex;flex-wrap:wrap;gap:6px}
.sd-map-views button{border:1px solid var(--workspace-line);background:var(--workspace-surface);color:var(--workspace-text-soft);border-radius:6px;padding:6px 12px;font-size:12px;white-space:nowrap}
.sd-map-views button:hover,.sd-map-views button[aria-pressed=true]{background:var(--workspace-accent-soft);color:var(--workspace-accent);border-color:var(--workspace-line-strong)}
.sd-workspace :is(button,select,input,summary):focus-visible{outline:2px solid var(--workspace-accent);outline-offset:2px}
.sd-legend .sd-load-dot{border-radius:50%;background:currentColor}
.sd-legend .sd-load-dot.hollow{background:var(--workspace-surface);border:1.5px solid currentColor}
.sd-station-card{margin-bottom:14px;padding-bottom:12px;border-bottom:1px solid var(--workspace-line)}
.sd-station-card dd,.sd-station-row strong{white-space:nowrap}
.sd-station-row span{text-align:left}
.sd-advanced{margin:12px 0;border-block:1px solid var(--line);padding:10px 0}.sd-advanced summary{cursor:pointer;color:var(--ink);font-weight:600}

.sd-gap-kpis>.sd-kpi:nth-child(n){display:flex}
.sd-gap-card{flex-direction:row;align-items:center;justify-content:flex-start;gap:12px}
.sd-gap-ring{background:conic-gradient(var(--workspace-orange) var(--progress),var(--workspace-green) 0)}
.sd-gap-copy{display:grid;gap:6px;min-width:0}
.sd-gap-copy>span{font-size:12px;font-weight:600;color:var(--workspace-text-soft)}
.sd-gap-copy>small{line-height:1.5;overflow-wrap:anywhere}
.sd-overview-strip{margin:0;padding:0 0 12px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;background:var(--workspace-bg-raised)}
.sd-overview-strip>div{padding:7px 11px;border:1px solid var(--line);border-radius:7px;background:var(--workspace-surface);display:flex;align-items:baseline;justify-content:space-between;gap:4px 8px;flex-wrap:wrap}
.sd-overview-strip dt{font-size:11px;color:var(--workspace-text-soft)}
.sd-overview-strip dd{margin:0;font-weight:650;white-space:nowrap}
.sd-allocation-list{list-style:none;margin:0;padding:0}
.sd-allocation-list li+li{border-top:1px solid var(--line);margin-top:8px;padding-top:8px}
.sd-allocation-list .sd-note{margin-top:5px}

.sd-header h1{font-size:16px;line-height:1.3;margin:0;font-weight:650}
.sd-header{justify-content:flex-start;flex-wrap:wrap}
.sd-actions{margin-left:auto;flex-wrap:wrap}
.sd-map-views button{padding:5px 10px}
.sd-map-views{flex-shrink:0}
.sd-content.sd-map-only{grid-template-columns:minmax(0,1fr)}
.sd-kpis{display:grid;gap:7px;padding:10px 0}
.sd-kpi,.sd-gap-kpis .sd-kpi{min-height:0;padding:10px 12px}
.sd-kpi>strong{font-size:22px}
.sd-ring{width:52px;height:52px}
.sd-ring strong{width:42px;height:42px;line-height:42px;font-size:19px}
.sd-tabs button{padding-inline:5px;letter-spacing:0}
.sd-overview-strip>div{padding:6px 7px}
.sd-overview-strip dt{font-size:10px}
@media(max-width:540px){
  .sd-header h1{font-size:14px}
  .sd-actions .sd-settings-toggle{display:none}
  .sd-actions button{padding-inline:7px}
  .sd-map-views button{padding-inline:7px}
}
</style>

<style scoped>
.area-list{max-height:200px;overflow:auto}
.area-list>*{display:grid;grid-template-columns:1.3fr repeat(3,1fr);text-align:right;width:100%;font-size:12px;padding:7px 3px;color:inherit;background:transparent;border:0;border-bottom:1px solid var(--line)}
.area-list>div{position:sticky;top:0;background:var(--workspace-surface)}
.area-list button:hover{cursor:pointer;background:var(--workspace-accent-soft)}
.area-list span:first-child{text-align:left}
.sd-standalone-title{font-size:18px;margin:0;padding:12px 16px;background:var(--workspace-surface)}
.sd-header{padding:6px 12px;min-height:49px}
.sd-header .sd-actions{margin-left:0;gap:7px}
.sd-header .sd-actions button{padding:6px 9px;min-height:32px;font-size:12px}
.sd-header .sd-actions button[aria-pressed=true]{background:var(--workspace-accent-soft);color:var(--workspace-accent);border-color:var(--workspace-line-strong)}
.sd-header .sd-region{height:32px;font-size:12px;padding:0 8px;gap:5px}
.sd-header .sd-region select{max-width:145px}
.sd-map-views{display:flex;gap:4px}
.sd-map-views button{background:var(--workspace-bg);border:1px solid var(--line);color:var(--workspace-text);border-radius:5px}
.sd-map-views button[aria-pressed=true]{background:var(--workspace-accent-soft);color:var(--workspace-accent);border-color:var(--workspace-line-strong)}
.sd-content:not(.sd-map-only){grid-template-columns:minmax(0,1fr) min(var(--sd-sidebar-width,440px),48%)}
.sd-sidebar{position:relative}
.sd-sidebar-resize{position:absolute;z-index:2;inset:0 auto 0 0;width:8px;cursor:col-resize;touch-action:none}
.sd-sidebar-resize:hover,.sd-sidebar-resize:focus-visible{background:var(--workspace-accent-soft);outline:1px solid var(--workspace-accent)}
.sd-tabs button{font-size:13px}
.sd-sidebar .sd-section h2,.sd-sidebar .sd-selection h2{font-size:16px}
.sd-sidebar .sd-note,.sd-sidebar .sd-caption,.sd-sidebar .sd-text-button,.sd-sidebar .area-list>*{font-size:12px}
.sd-sidebar .sd-overview-strip dt,.sd-sidebar .sd-rank-row{font-size:13px}
.sd-sidebar .sd-overview-strip dd{font-size:15px}
@media(max-width:850px){
  .sd-content:not(.sd-map-only){grid-template-columns:minmax(0,1fr)}
  .sd-sidebar-resize{display:none}
}
@media(max-width:540px){.sd-actions .sd-settings-toggle{display:inline-flex}}
</style>
