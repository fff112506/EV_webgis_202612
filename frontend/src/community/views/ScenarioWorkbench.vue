<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import DiagnosisMap from '../components/DiagnosisMap.vue'
import ScenarioParameters from '../components/ScenarioParameters.vue'
import ScenarioResults from '../components/ScenarioResults.vue'
import AnalysisModuleToolbar from '../../components/AnalysisModuleToolbar.vue'
import { getCommunityBalances } from '../api/community.js'
import { getScenarioParameters, runScenario, getScenarioCommunities, getScenarioSummary, getScenarioHourly, getScenarioHourlyMap } from '../api/scenario.js'

defineProps({ embedded: Boolean })

const stages = [
  {id:'demand',label:'需求测算'}, {id:'supply',label:'供给测算'}, {id:'diagnosis',label:'平衡诊断'},
]
const layerGroups = {
  demand: [['estimated_nev','新能源汽车规模'],['total_demand','日均总充电需求'],['home_demand','居住地意向需求']],
  supply: [['private_chargers','私人充电桩规模'],['effective_capacity','居住地有效容量'],['home_supply','居住地服务量'],['work_served','工作地潜在服务量']],
  diagnosis: [['scenario_diagnosis','综合供需诊断'],['home_satisfaction','居住地需求满足率'],['home_gap','居住地充电缺口'],
    ['external_demand','外部充电需求'],['public_demand','公共充电需求'],['public_dependency','公共充电依赖度'],
    ['hourly_home_served','分时居住地服务量'],['hourly_work_served','分时工作地服务量'],
    ['hourly_public_demand','分时公共充电需求'],['hourly_total_demand','分时总充电负荷']],
}

const stage = ref('demand'), dayType = ref('weekday'), district = ref('all'), selectedId = ref(null)
const settingsOpen = ref(true)
const activeLayer = ref('total_demand'), highlight = ref(null), highlightLayer = ref(null)
const layersByStage = {demand:'total_demand', supply:'private_chargers', diagnosis:'scenario_diagnosis'}
const parameters = ref({}), defaults = ref({}), applied = ref({}), scenarioId = ref('')
const metadata = shallowRef([]), communities = shallowRef([]), summary = shallowRef({}), hourly = shallowRef([])
const detailHourly = shallowRef([]), hourlyData = shallowRef([]), hour = ref(12), hourlyLoading = ref(false)
const calculating = ref(false), loading = ref(true), error = ref(''), detailError = ref(''), mapError = ref(''), mapRef = ref(null)
const busy = computed(() => calculating.value || loading.value)
const isHourly = computed(() => activeLayer.value.startsWith('hourly_'))
const dirty = computed(() => JSON.stringify(parameters.value) !== JSON.stringify(applied.value))
const status = computed(() => {
  if (calculating.value) return '正在执行测算…'
  if (loading.value) return '正在加载分析结果…'
  if (error.value) return '测算或结果加载失败'
  if (dirty.value) return '参数已修改，仍显示上次测算结果'
  return scenarioId.value ? '当前情景测算完成' : '等待测算'
})
const districts = computed(() => [...new Map(metadata.value.filter(row => row.district_id != null)
  .map(row => [String(row.district_id),row.district_name || String(row.district_id)]))]
  .map(([id,name]) => ({id,name})))
const visibleCommunities = computed(() => district.value === 'all' ? communities.value
  : communities.value.filter(row => String(row.district_id) === district.value))
const selected = computed(() => visibleCommunities.value.find(row => String(row.community_id) === String(selectedId.value)))
const scope = computed(() => districts.value.find(item => item.id === district.value)?.name || '武汉市全域')
const clock = computed(() => `${String(hour.value).padStart(2,'0')}:00`)
const dayRows = new Map()
let requestVersion = 0
let scopeRequest, detailRequest, hourlyRequest
let mounted = true

function changeStage(id) {
  layersByStage[stage.value] = activeLayer.value
  stage.value = id
  activeLayer.value = layersByStage[id]
  highlight.value = null
}

async function selectHighlight(layer, key) {
  if (activeLayer.value !== layer) activeLayer.value = layer
  highlightLayer.value = layer
  highlight.value = highlight.value === key ? null : key
  if (highlight.value != null) {
    await nextTick()
    mapRef.value?.fitHighlighted()
  }
}

function mergeMetadata(rows) {
  const lookup = new Map(metadata.value.map(row => [String(row.community_id),row]))
  return rows.map(row => {
    const base = lookup.get(String(row.community_id)) || {}
    return {community_name:base.community_name, district_name:base.district_name, longitude:base.longitude,
      latitude:base.latitude, estimated_households:base.estimated_households, estimated_parking:base.estimated_parking, ...row}
  })
}

async function refresh() {
  if (!scenarioId.value) return
  scopeRequest?.abort()
  const controller = new AbortController()
  scopeRequest = controller
  const version = ++requestVersion
  const id = scenarioId.value, day = dayType.value, area = district.value
  const cacheKey = `${id}:${day}`
  loading.value = true
  error.value = ''
  summary.value = {}
  hourly.value = []
  communities.value = dayRows.get(cacheKey) || []
  try {
    const [rows, stats, curve] = await Promise.all([
      dayRows.get(cacheKey) || getScenarioCommunities(id, day, 'all', null, controller.signal).then(mergeMetadata),
      getScenarioSummary(id, day, area, null, controller.signal),
      getScenarioHourly(id, day, area, null, controller.signal),
    ])
    if (controller.signal.aborted || version !== requestVersion) return
    dayRows.set(cacheKey, rows)
    communities.value = rows
    summary.value = stats
    hourly.value = curve
  } catch (e) {
    if (controller.signal.aborted || version !== requestVersion) return
    error.value = e.status === 404 ? '情景缓存已失效，请重新执行测算。' : e.message
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

async function calculate() {
  if (busy.value) return
  calculating.value = true
  error.value = ''
  const snapshot = {...parameters.value}
  try {
    const result = await runScenario(snapshot)
    if (!mounted) return
    dayRows.clear()
    scenarioId.value = result.scenario_id
    applied.value = snapshot
    await refresh()
  } catch (e) {
    if (mounted) error.value = e.message
  } finally {
    calculating.value = false
  }
}

function selectCommunity(row, locate = false) {
  selectedId.value = row.community_id
  if (locate) mapRef.value?.locateCommunity(row.community_id)
}

async function selectRanking(key) {
  if (district.value === 'all') {
    district.value = key
  } else {
    const row = visibleCommunities.value.find(item => String(item.community_id) === key)
    if (row) selectCommunity(row, true)
  }
}

watch(activeLayer, layer => { if (layer !== highlightLayer.value) highlight.value = null })
watch(district, async () => {
  selectedId.value = null
  highlight.value = null
  await nextTick()
  mapRef.value?.fitFeatures()
})
watch([dayType, district], refresh)

watch([scenarioId, dayType, district, selectedId, stage], async () => {
  detailRequest?.abort()
  detailHourly.value = []
  detailError.value = ''
  if (!scenarioId.value || selectedId.value == null || stage.value !== 'diagnosis') return
  const controller = new AbortController()
  detailRequest = controller
  try {
    const curve = await getScenarioHourly(scenarioId.value, dayType.value, district.value, selectedId.value, controller.signal)
    if (!controller.signal.aborted) detailHourly.value = curve
  } catch (e) {
    if (!controller.signal.aborted) detailError.value = e.message
  }
})

watch([scenarioId, dayType, district, hour, activeLayer], async () => {
  hourlyRequest?.abort()
  hourlyData.value = []
  hourlyLoading.value = false
  mapError.value = ''
  if (!scenarioId.value || !isHourly.value) return
  const controller = new AbortController()
  hourlyRequest = controller
  hourlyLoading.value = true
  try {
    const rows = await getScenarioHourlyMap(scenarioId.value, dayType.value, hour.value, district.value, controller.signal)
    if (!controller.signal.aborted) hourlyData.value = rows
  } catch (e) {
    if (!controller.signal.aborted) mapError.value = e.message
  } finally {
    if (!controller.signal.aborted) hourlyLoading.value = false
  }
})

onMounted(async () => {
  try {
    const [p, rows] = await Promise.all([getScenarioParameters(),getCommunityBalances()])
    if (!mounted) return
    defaults.value = {...p}
    parameters.value = {...p}
    metadata.value = rows
    loading.value = false
    await calculate()
  } catch (e) {
    if (mounted) error.value = e.message
  } finally {
    loading.value = false
  }
})

onBeforeUnmount(() => {
  mounted = false
  scopeRequest?.abort()
  detailRequest?.abort()
  hourlyRequest?.abort()
})
</script>

<template>
  <section class="workbench">
    <AnalysisModuleToolbar standalone-class="community-heading" title="小区供需专题" :embedded="embedded" />
    <nav class="stages" aria-label="小区供需分析功能">
      <button class="settings-toggle" type="button" aria-controls="community-settings" :aria-expanded="settingsOpen"
              @click="settingsOpen=!settingsOpen">{{settingsOpen ? '收起设置' : '展开设置'}}</button>
      <div class="stage-buttons">
        <button v-for="item in stages" :key="item.id" type="button" :aria-pressed="stage===item.id" @click="changeStage(item.id)">{{item.label}}</button>
      </div>
    </nav>
    <div class="workspace" :class="{'settings-closed': !settingsOpen}">
      <aside v-show="settingsOpen" id="community-settings" class="left" aria-label="分析设置">
        <ScenarioParameters v-model="parameters" :defaults="defaults" :busy="busy" :status="status" :day-type="dayType"
                            @run="calculate" @reset="parameters = {...defaults}">
          <label><span>分析指标</span><select v-model="activeLayer">
            <option v-for="[key,label] in layerGroups[stage]" :key="key" :value="key">{{label}}</option>
          </select></label>
          <label><span>分析行政区</span><select v-model="district" :disabled="calculating || !scenarioId">
            <option value="all">武汉市全域</option><option v-for="d in districts" :key="d.id" :value="d.id">{{d.name}}</option>
          </select></label>
          <div class="day-switch" role="group" aria-label="日期类型">
            <button type="button" :aria-pressed="dayType==='weekday'" :disabled="calculating || !scenarioId" @click="dayType='weekday'">工作日</button>
            <button type="button" :aria-pressed="dayType==='weekend'" :disabled="calculating || !scenarioId" @click="dayType='weekend'">周末</button>
          </div>
        </ScenarioParameters>
      </aside>

      <main class="center" aria-label="小区供需分析地图">
        <DiagnosisMap ref="mapRef" :scenario-mode="true" :communities="visibleCommunities" :active-layer="activeLayer"
                      :day-type="dayType" :selected-id="selectedId" :hourly-data="hourlyData" :highlight="highlight" :highlight-layer="highlightLayer"
                      @select-community="selectCommunity" />
        <div class="map-tools">
          <button type="button" @click="mapRef?.fitFeatures()">定位当前范围</button>
          <button v-if="highlight != null" type="button" @click="highlight=null">清除高亮</button>
        </div>
        <div v-if="isHourly" class="time-control">
          <label for="community-map-hour">{{clock}}</label>
          <input id="community-map-hour" v-model.number="hour" aria-label="地图时刻" type="range" min="0" max="23" step="1">
          <small v-if="hourlyLoading" role="status">加载分时数据…</small>
          <small v-else-if="mapError" role="alert">{{mapError}}</small>
        </div>
      </main>

      <ScenarioResults class="right" :stage="stage" :layer="activeLayer" :active-class="highlight" :summary="summary" :rows="visibleCommunities"
                       :selected="selected" :district="district" :scope="scope" :hourly="selected ? detailHourly : hourly"
                       :hour="hour" :busy="busy" :error="error || detailError" @back="selectedId=null"
                       @highlight="selectHighlight" @rank="selectRanking" @hour="hour=$event" />
    </div>
  </section>
</template>

<style scoped>
.workbench { flex:1; min-height:0; display:flex; flex-direction:column; overflow:hidden; color:var(--workspace-text); font-size:13px; }
.workbench :deep(.community-heading) { min-height:58px; box-sizing:border-box; padding-inline:24px; background:var(--workspace-surface); border-bottom:1px solid var(--workspace-line); }
.stages { display:grid; grid-template-columns:1fr auto 1fr; align-items:center; gap:6px; flex:none; padding:7px 10px; background:var(--workspace-surface); border-bottom:1px solid var(--workspace-line); }
.stage-buttons { display:flex; flex-wrap:wrap; justify-content:center; gap:6px; }
.stages button,.map-tools button,.day-switch button { padding:6px 10px; color:inherit; font:inherit; cursor:pointer; background:var(--workspace-bg); border:1px solid var(--workspace-line); border-radius:5px; }
.stage-buttons button { min-width:min(20vw,124px); font-size:14px; font-weight:650; min-height:33px; }
.settings-toggle { justify-self:start; white-space:nowrap; }
button[aria-pressed=true] { background:#14666e; border-color:#36878d; color:#f2ffff; }
button:disabled { opacity:.58; cursor:default; }
.workspace { display:grid; grid-template-columns:minmax(208px,17fr) minmax(0,58fr) minmax(318px,25fr); grid-template-rows:minmax(0,1fr); min-height:0; flex:1; }
.left,.right { min-width:0; min-height:0; overflow:hidden; background:var(--workspace-surface); }
.left { border-right:1px solid var(--workspace-line); }
.right { border-left:1px solid var(--workspace-line); }
.center { position:relative; min-width:0; min-height:0; }
.day-switch { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-top:9px; }
.map-tools { position:absolute; top:52px; right:12px; display:flex; flex-direction:column; gap:5px; }
.map-tools button { background:var(--workspace-surface); }
.time-control { position:absolute; bottom:26px; right:12px; display:flex; align-items:center; flex-wrap:wrap; gap:6px; padding:6px 8px; max-width:46%; background:var(--workspace-surface); border:1px solid var(--workspace-line); border-radius:5px; }
.time-control input { min-width:48px; flex:1; accent-color:var(--workspace-accent); }
.time-control small { flex-basis:100%; }
@media(max-width:900px) {
  .workspace { grid-template-columns:minmax(172px,21fr) minmax(0,50fr) minmax(248px,29fr); }
}
@media(max-width:660px) {
  .stages { grid-template-columns:auto minmax(0,1fr); }
  .stage-buttons button { min-width:0; padding-inline:6px; }
  .workspace { display:flex; flex-direction:column; overflow:auto; }
  .left,.right { min-height:0; flex:none; }
  .left { height:min(440px,56dvh); }
  .right { min-height:320px; max-height:62dvh; }
  .center { height:48dvh; min-height:280px; flex:none; }
}
.workspace.settings-closed { grid-template-columns:minmax(0,1fr) max(318px,25%); }
@media(max-width:900px) { .workspace.settings-closed { grid-template-columns:minmax(0,1fr) minmax(248px,29%); } }
</style>
