<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import DiagnosisMap from '../components/DiagnosisMap.vue'
import ScenarioParameters from '../components/ScenarioParameters.vue'
import { getCommunityBalances } from '../api/community.js'

import {
  getScenarioParameters,
  runScenario,
  getScenarioCommunities,
  getScenarioSummary,
  getScenarioHourly,
  getScenarioHourlyMap
} from '../api/scenario.js'

const stage = ref('demand')
const dayType = ref('weekday')
const district = ref('all')
const selectedId = ref(null)
const activeLayer = ref('total_demand')

const parameters = ref({})
const defaults = ref({})
const applied = ref({})
const scenarioId = ref('')

const metadata = ref([])
const communities = ref([])
const summary = ref({})
const hourly = ref([])

const hour = ref(12)
const hourlyData = ref([])
const hourlyLoading = ref(false)

const isHourly = computed(() =>
  activeLayer.value.startsWith('hourly_')
)

let hourlyAbort = null

const currentHour = computed(() =>
  hourly.value.find(row => Number(row.hour) === hour.value)
)

const busy = ref(false)
const error = ref('')
const mapRef = ref(null)

let requestVersion = 0

const stages = [
  { id: 'demand', label: '01 需求测算' },
  { id: 'supply', label: '02 供给测算' },
  { id: 'diagnosis', label: '03 平衡诊断' }
]

const layerGroups = {
  demand: [
    ['estimated_nev', '新能源汽车规模'],
    ['total_demand', '日均总充电需求'],
    ['home_demand', '居住地意向需求']
  ],
  supply: [
    ['private_chargers', '私人充电桩规模'],
    ['effective_capacity', '居住地有效容量'],
    ['home_supply', '居住地服务量'],
    ['work_served', '工作地潜在服务量']
  ],
  diagnosis: [
    ['scenario_diagnosis', '综合供需诊断'],
    ['home_satisfaction', '居住地需求满足率'],
    ['home_gap', '居住地充电缺口'],
    ['external_demand', '外部充电需求'],
    ['public_demand', '公共充电需求'],
    ['public_dependency', '公共充电依赖度'],
    ['hourly_home_served', '分时居住地服务量'],
    ['hourly_work_served', '分时工作地服务量'],
    ['hourly_public_demand', '分时公共充电需求'],
    ['hourly_total_demand', '分时总充电负荷']
  ]
}

const metricGroups = {
  demand: [
    ['estimated_nev', '新能源汽车估算数量', '辆'],
    ['total_demand', '日均总充电需求', 'kWh/日'],
    ['home_demand', '居住地意向需求', 'kWh/日']
  ],
  supply: [
    ['private_chargers', '私人充电桩估算数量', '个'],
    ['effective_capacity', '居住地有效容量', 'kWh/日'],
    ['home_supply', '居住地测算服务量', 'kWh/日'],
    ['work_intended_demand', '工作地意向需求', 'kWh/日'],
    ['work_served', '工作地潜在服务量', 'kWh/日']
  ],
  diagnosis: [
    ['home_satisfaction', '居住地需求满足率', '%'],
    ['home_gap', '居住地充电缺口', 'kWh/日'],
    ['external_demand', '外部充电需求', 'kWh/日'],
    ['public_demand', '公共充电需求', 'kWh/日'],
    ['public_dependency', '公共充电依赖度', '%'],
    ['allocated_public_demand', '已空间分配公共需求', 'kWh/日'],
    ['unallocated_public_demand', '未空间分配公共需求', 'kWh/日']
  ]
}

const districts = computed(() => {
  const lookup = new Map()

  for (const row of metadata.value) {
    if (row.district_id != null) {
      lookup.set(
        String(row.district_id),
        row.district_name || String(row.district_id)
      )
    }
  }

  return [...lookup].map(([id, name]) => ({ id, name }))
})

const visibleCommunities = computed(() =>
  communities.value.filter(row =>
    district.value === 'all' ||
    String(row.district_id) === district.value
  )
)

const selected = computed(() =>
  visibleCommunities.value.find(row =>
    String(row.community_id) === String(selectedId.value)
  )
)

const diagnosisTypes = [
  ['balanced', '供需相对协调型', '#459e88'],
  ['external_compensation', '外部补充型', '#91b85b'],
  ['home_supply_shortage', '居住地供给不足型', '#d5b35c'],
  ['high_public_dependency', '公共充电高依赖型', '#df9250'],
  ['compound_risk', '复合失衡风险型', '#b64d59'],
  ['unavailable', '无法评估', '#aeb5bd']
]

const diagnosisStats = computed(() => {
  const rows = visibleCommunities.value
  const total = rows.length

  return diagnosisTypes.map(([key, label, color]) => {
    const count = rows.filter(
      r => r.comprehensive_diagnosis_type === key
    ).length

    return {
      key, label, color, count,
      percent: total ? count / total * 100 : 0
    }
  })
})

const selectedDiagnosis = computed(() =>
  diagnosisTypes.find(
    item => item[0] ===
      selected.value?.comprehensive_diagnosis_type
  )
)

const dirty = computed(() =>
  JSON.stringify(parameters.value) !== JSON.stringify(applied.value)
)

const peak = computed(() =>
  Math.max(1, ...hourly.value.map(
    row => Number(row.hourly_total_demand) || 0
  ))
)

function format(value, unit) {
  if (value == null || !Number.isFinite(Number(value))) {
    return '无数据'
  }

  if (unit === '%') {
    return `${(Number(value) * 100).toFixed(2)}%`
  }

  return Number(value).toLocaleString('zh-CN', {
    maximumFractionDigits: 1
  })
}

function changeStage(id) {
  stage.value = id
  activeLayer.value = layerGroups[id][0][0]
}

function mergeMetadata(rows) {
  const lookup = new Map(
    metadata.value.map(row => [String(row.community_id), row])
  )

  return rows.map(row => {
    const base = lookup.get(String(row.community_id)) || {}

    // 仅复用空间位置与名称，不混入基准测算指标
    return {
      community_name: base.community_name,
      district_name: base.district_name,
      longitude: base.longitude,
      latitude: base.latitude,
      ...row
    }
  })
}

async function refresh() {
  if (!scenarioId.value) return

  const version = ++requestVersion
  const id = scenarioId.value
  const day = dayType.value
  const area = district.value
  const community = selectedId.value

  busy.value = true
  error.value = ''

  try {
    const [rows, stats, curve] = await Promise.all([
      getScenarioCommunities(id, day, 'all'),
      getScenarioSummary(id, day, area, community),
      getScenarioHourly(id, day, area, community)
    ])

    if (version !== requestVersion) return

    communities.value = mergeMetadata(rows)
    summary.value = stats
    hourly.value = curve
  } catch (e) {
    if (version !== requestVersion) return

    communities.value = []
    summary.value = {}
    hourly.value = []

    error.value = e.status === 404
      ? '情景缓存已失效，请重新执行测算。'
      : e.message
  } finally {
    if (version === requestVersion) busy.value = false
  }
}

async function calculate() {
  if (busy.value) return

  busy.value = true
  error.value = ''

  const snapshot = { ...parameters.value }

  try {
    const result = await runScenario(snapshot)

    scenarioId.value = result.scenario_id
    applied.value = snapshot

    await refresh()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function resetParameters() {
  parameters.value = { ...defaults.value }
}

function selectCommunity(row) {
  if (!busy.value) {
    selectedId.value = row.community_id
  }
}

watch(dayType, refresh)

watch(district, () => {
  if (selectedId.value !== null) {
    selectedId.value = null
  } else {
    refresh()
  }
})

watch(selectedId, refresh)

async function loadHourlyMap() {
  hourlyAbort?.abort()
  hourlyData.value = []
  hourlyLoading.value = false

  if (!scenarioId.value || !isHourly.value) return

  const controller = new AbortController()
  hourlyAbort = controller
  hourlyLoading.value = true

  try {
    const rows = await getScenarioHourlyMap(
      scenarioId.value,
      dayType.value,
      hour.value,
      district.value,
      controller.signal
    )

    if (!controller.signal.aborted) {
      hourlyData.value = rows
    }
  } catch (e) {
    if (!controller.signal.aborted) {
      error.value = e.message
    }
  } finally {
    if (!controller.signal.aborted) {
      hourlyLoading.value = false
    }
  }
}

watch(
  [scenarioId, dayType, district, hour, activeLayer],
  loadHourlyMap
)

onMounted(async () => {
  busy.value = true

  try {
    const [p, rows] = await Promise.all([
      getScenarioParameters(),
      getCommunityBalances()
    ])

    defaults.value = { ...p }
    parameters.value = { ...p }
    metadata.value = rows

    busy.value = false
    await calculate()
  } catch (e) {
    error.value = e.message
    busy.value = false
  }
})
</script>

<template>
  <section class="workbench">
    <header class="toolbar">
      <strong>小区多场景供需平衡分析</strong>

      <select v-model="district" :disabled="busy">
        <option value="all">武汉市全域</option>
        <option
          v-for="d in districts"
          :key="d.id"
          :value="d.id"
        >
          {{ d.name }}
        </option>
      </select>

      <select v-model="dayType" :disabled="busy">
        <option value="weekday">工作日</option>
        <option value="weekend">周末</option>
      </select>

      <span v-if="busy">正在加载或测算…</span>
      <span v-else-if="dirty">参数已修改，尚未测算</span>
      <span v-else-if="scenarioId">当前情景已计算</span>
    </header>

    <div class="stages">
      <button
        v-for="item in stages"
        :key="item.id"
        :class="{ active: stage === item.id }"
        @click="changeStage(item.id)"
      >
        {{ item.label }}
      </button>
    </div>

    <div v-if="error" class="error">{{ error }}</div>

    <div class="workspace">
      <aside class="left">
        <ScenarioParameters
          v-model="parameters"
          :stage="stage"
          :busy="busy"
          @run="calculate"
          @reset="resetParameters"
        />
      </aside>

      <main class="center">
        <div class="layer-bar">
          <select v-model="activeLayer">
            <option
              v-for="layer in layerGroups[stage]"
              :key="layer[0]"
              :value="layer[0]"
            >
              {{ layer[1] }}
            </option>
          </select>

          <button @click="mapRef?.fitFeatures()">
            定位当前范围
          </button>
        </div>

        <div class="map-container">
          <DiagnosisMap
            ref="mapRef"
            :scenario-mode="true"
            :communities="visibleCommunities"
            :active-layer="activeLayer"
            :day-type="dayType"
            :selected-id="selectedId"
            :hourly-data="hourlyData"
            @select-community="selectCommunity"
          />
        </div>

        <div v-if="isHourly" class="time-control">
          <strong>{{ String(hour).padStart(2, '0') }}:00</strong>

          <input
            v-model.number="hour"
            type="range"
            min="0"
            max="23"
            step="1"
          />

          <span v-if="hourlyLoading">加载中…</span>

          <span v-else>
            当前范围负荷：
            {{ format(currentHour?.hourly_total_demand) }} kWh
          </span>
        </div>

        <div v-if="stage === 'diagnosis'" class="hourly">
          <strong>24小时充电负荷（kWh）</strong>

          <div class="chart">
            <div
              v-for="row in hourly"
              :key="row.hour"
              class="bar-column"
              :class="{ 'selected-hour': Number(row.hour) === hour }"
              :title="`${row.hour}:00 · ${format(row.hourly_total_demand)} kWh`"
              @click="hour = Number(row.hour)"
            >
              <div
                class="bar"
                :style="{
                  height: `${100 * (Number(row.hourly_total_demand) || 0) / peak}%`
                }"
              ></div>
              <small>{{ row.hour }}</small>
            </div>
          </div>
        </div>
      </main>

      <aside class="right">
        <h3>
          {{ selected?.community_name || '当前范围统计' }}
        </h3>

        <button
          v-if="selected"
          :disabled="busy"
          @click="selectedId = null"
        >
          返回区域统计
        </button>

        <p>
          有效小区：
          {{ summary.valid_count ?? '—' }} /
          {{ summary.community_count ?? '—' }}
        </p>

        <section v-if="stage === 'diagnosis'">
          <h3>综合诊断分类</h3>

          <div
            v-for="item in diagnosisStats"
            :key="item.key"
            class="diagnosis-stat"
          >
            <div class="diagnosis-stat-label">
              <span>
                <i :style="{ background: item.color }"></i>
                {{ item.label }}
              </span>
              <strong>{{ item.count }}</strong>
            </div>

            <div class="diagnosis-track">
              <div :style="{
                width: item.percent + '%',
                background: item.color
              }"></div>
            </div>

            <small>{{ item.percent.toFixed(2) }}%</small>
          </div>

          <p v-if="selectedDiagnosis">
            选中小区：{{ selectedDiagnosis[1] }}
          </p>
        </section>

        <div
          v-for="metric in metricGroups[stage]"
          :key="metric[0]"
          class="metric"
        >
          <small>{{ metric[1] }}</small>
          <strong>
            {{ format(summary[metric[0]], metric[2]) }}
          </strong>
          <small v-if="metric[2] !== '%'">{{ metric[2] }}</small>
        </div>

        <p class="note">
          模型估算结果，非实时充电负荷。
          公共需求空间分配不代表实际供给满足。
        </p>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.workbench {
  display: flex;
  flex-direction: column;
  gap: 8px;
  height: 100%;
  min-height: 650px;
  padding: 10px;
  box-sizing: border-box;
}
.toolbar, .stages, .layer-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.toolbar { padding: 8px; }
.workspace {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr) 270px;
  flex: 1;
  min-height: 0;
  gap: 10px;
}
.left, .right {
  overflow: auto;
  min-height: 0;
  background: var(--workspace-surface);
  border-radius: 6px;
}
.right { padding: 12px; }
.center {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  gap: 8px;
}
.map-container { flex: 1; min-height: 420px; }
.metric {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 0;
  border-bottom: 1px solid var(--workspace-line);
}
.metric strong { font-size: 21px; }
small, .note { color: var(--workspace-text-soft); }
button, select {
  padding: 7px 10px;
  color: var(--workspace-text);
  background: var(--workspace-surface);
  border: 1px solid var(--workspace-line);
  border-radius: 4px;
}
.active {
  color: var(--workspace-accent);
  border-color: var(--workspace-accent);
}
.error { color: var(--workspace-red); }
.hourly {
  padding: 10px;
  background: var(--workspace-surface);
}
.chart {
  display: flex;
  align-items: flex-end;
  height: 100px;
  gap: 3px;
  margin-top: 8px;
}
.bar-column {
  flex: 1;
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  text-align: center;
  cursor: pointer;
}
.bar { background: #4b9b83; min-height: 0; }
.bar-column small { font-size: 9px; }
.time-control {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px;
  background: var(--workspace-surface);
}
.time-control input {
  flex: 1;
  min-width: 0;
}
.selected-hour .bar {
  background: #e5b65a;
}

.workbench {
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.workspace {
  min-height: 0;
  overflow: hidden;
}

.center {
  overflow-y: auto;
  overflow-x: hidden;
}

.map-container {
  flex: 1 0 420px;
  min-height: 420px;
}

.layer-bar,
.time-control,
.hourly {
  flex-shrink: 0;
}

.left,
.right {
  overflow-y: auto;
}

.workbench {
  flex: 1;
  height: 0;
  min-height: 0;
  overflow: hidden;
}

.toolbar,
.stages {
  flex-shrink: 0;
}

.workspace {
  flex: 1;
  height: 0;
  min-height: 0;
  grid-template-rows: minmax(0, 1fr);
  overflow: hidden;
}

.left,
.center,
.right {
  height: 100%;
  min-height: 0;
  overflow-y: scroll;
  overflow-x: hidden;
  box-sizing: border-box;
  scrollbar-width: auto;
  scrollbar-gutter: stable;
}

.map-container {
  flex: 1 0 420px;
  min-height: 420px;
}

.layer-bar,
.time-control,
.hourly {
  flex-shrink: 0;
}

.left::-webkit-scrollbar,
.center::-webkit-scrollbar,
.right::-webkit-scrollbar {
  width: 10px;
}

.left::-webkit-scrollbar-thumb,
.center::-webkit-scrollbar-thumb,
.right::-webkit-scrollbar-thumb {
  background: #788899;
  border-radius: 5px;
}

.left::-webkit-scrollbar-track,
.center::-webkit-scrollbar-track,
.right::-webkit-scrollbar-track {
  background: #253344;
}

.diagnosis-stat {
  margin: 12px 0;
}

.diagnosis-stat-label {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
}

.diagnosis-stat-label i {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  margin-right: 5px;
}

.diagnosis-track {
  height: 6px;
  margin-top: 6px;
  border-radius: 3px;
  background: #263544;
  overflow: hidden;
}

.diagnosis-track > div {
  height: 100%;
  border-radius: 3px;
}
</style>
