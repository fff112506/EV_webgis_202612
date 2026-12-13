<script setup>
import {
  ref,
  computed,
  watch,
  onMounted,
  onBeforeUnmount,
  onActivated,
  nextTick
} from 'vue'
import DiagnosisMap from '../components/DiagnosisMap.vue'
import DiagnosisFilter from '../components/DiagnosisFilter.vue'
import DiagnosisStatistics from '../components/DiagnosisStatistics.vue'
import DiagnosisDetail from '../components/DiagnosisDetail.vue'
import DiagnosisTimeline from '../components/DiagnosisTimeline.vue'
import {
  getCommunityDiagnosis,
  getDiagnosisHourly,
  getDiagnosisHourlyMap,
  getPublicPressure,
  getWorkplaceSupply,
  getDiagnosisDetail
} from '../api/diagnosis.js'
import {
  createDiagnosisFilters,
  filterDiagnosis,
  calculateDiagnosisStatistics,
  calculateDiagnosisDistricts,
  isHourlyLayer,
  isFacilityLayer
} from '../utils/diagnosisModel.js'

// ========================================
// 1. 页面状态与请求控制器
// ========================================

const dayType = ref('weekday')
const filters = ref(createDiagnosisFilters())
const activeLayer = ref('comprehensive_diagnosis_type')
const hour = ref(12)

const communities = ref([])
const hourly = ref([])
const hourlyData = ref([])
const facilities = ref([])
const workplaces = ref([])

const selected = ref(null)
const loading = ref(false)
const error = ref('')
const mapRef = ref(null)

let mainAbort = null
let layerAbort = null
let curveAbort = null
let detailAbort = null

// ========================================
// 2. 计算属性（筛选、统计与范围说明）
// ========================================

const filtered = computed(() =>
  filterDiagnosis(communities.value, filters.value)
)

const stats = computed(() =>
  calculateDiagnosisStatistics(filtered.value)
)

const districtStats = computed(() =>
  calculateDiagnosisDistricts(filtered.value)
)

const districts = computed(() =>
  calculateDiagnosisDistricts(communities.value).sort((a, b) =>
    String(a.district_name).localeCompare(String(b.district_name), 'zh-CN')
  )
)

const scope = computed(() => {
  if (filters.value.district === 'all') {
    return '全市，不含小区属性筛选'
  }

  const target = districts.value.find(
    d => String(d.district_id) === String(filters.value.district)
  )
  return `${target?.district_name || '行政区'}，不含小区属性筛选`
})

// ========================================
// 3. 数据加载与交互方法
// ========================================

function fail(e) {
  if (e.name !== 'AbortError') {
    error.value = e.message
  }
}

function closeDetail() {
  detailAbort?.abort()
  selected.value = null
}

async function reload() {
  mainAbort?.abort()
  const c = (mainAbort = new AbortController())

  loading.value = true
  error.value = ''
  communities.value = []
  closeDetail()

  try {
    const data = await getCommunityDiagnosis(dayType.value, 'all', c.signal)
    if (!c.signal.aborted) {
      communities.value = data
    }
  } catch (e) {
    fail(e)
  } finally {
    if (!c.signal.aborted) {
      loading.value = false
    }
  }
}

async function loadCurve() {
  curveAbort?.abort()
  const c = (curveAbort = new AbortController())
  hourly.value = []

  try {
    const data = await getDiagnosisHourly(
      dayType.value,
      filters.value.district,
      c.signal
    )
    if (!c.signal.aborted) {
      hourly.value = data
    }
  } catch (e) {
    fail(e)
  }
}

async function loadLayer() {
  layerAbort?.abort()
  const c = (layerAbort = new AbortController())

  hourlyData.value = []
  facilities.value = []
  workplaces.value = []

  try {
    let data

    if (isHourlyLayer(activeLayer.value)) {
      data = await getDiagnosisHourlyMap(
        dayType.value,
        hour.value,
        filters.value.district,
        c.signal
      )
      if (!c.signal.aborted) {
        hourlyData.value = data
      }
    } else if (activeLayer.value === 'public_location_pressure') {
      data = await getPublicPressure(dayType.value, c.signal)
      if (!c.signal.aborted) {
        facilities.value = data
      }
    } else if (activeLayer.value === 'workplace_capacity') {
      data = await getWorkplaceSupply(
        dayType.value,
        filters.value.district,
        c.signal
      )
      if (!c.signal.aborted) {
        workplaces.value = data
      }
    }
  } catch (e) {
    fail(e)
  }
}

async function selectCommunity(row) {
  closeDetail()
  selected.value = row

  const c = (detailAbort = new AbortController())

  try {
    const data = await getDiagnosisDetail(
      row.community_id,
      dayType.value,
      c.signal
    )
    if (!c.signal.aborted) {
      selected.value = data
    }
  } catch (e) {
    fail(e)
  }
}

function selectFacility(row) {
  closeDetail()
  selected.value = row
}

function reset() {
  filters.value = createDiagnosisFilters()
  activeLayer.value = 'comprehensive_diagnosis_type'
  hour.value = 12
  closeDetail()
  mapRef.value?.resetView()
}

// ========================================
// 4. 监听与生命周期
// ========================================

watch(dayType, () => {
  reload()
  loadCurve()
  loadLayer()
})

watch(() => filters.value.district, () => {
  closeDetail()
  loadCurve()
  loadLayer()
})

watch(activeLayer, () => {
  closeDetail()
  loadLayer()
})

watch(hour, () => {
  if (isHourlyLayer(activeLayer.value)) {
    loadLayer()
  }
})

watch(filtered, rows => {
  if (
    selected.value?.community_id &&
    !rows.some(
      r => String(r.community_id) === String(selected.value.community_id)
    )
  ) {
    closeDetail()
  }
})

onMounted(() => {
  reload()
  loadCurve()
  loadLayer()
})

onActivated(() => {
  nextTick(() => {
    mapRef.value?.updateSize()
  })
})

onBeforeUnmount(() => {
  ;[mainAbort, layerAbort, curveAbort, detailAbort].forEach(c => c?.abort())
})
</script>

<template>
  <div class="diagnosis-page">

    <!-- 左侧：筛选与图层控制 -->
    <aside>
      <DiagnosisFilter
        v-model:filters="filters"
        v-model:dayType="dayType"
        v-model:activeLayer="activeLayer"
        :districts="districts"
        :count="filtered.length"
        @reset="reset"
      />
    </aside>

    <!-- 中央：地图与时间轴 -->
    <main>
      <div class="notice">
        数据库模型估算 · {{ dayType === 'weekday' ? '工作日' : '周末' }}
        <span v-if="loading">· 加载中</span>
        <span v-if="error" class="error"> · {{ error }}</span>
        <button v-if="error" @click="reload">重试</button>
      </div>

      <DiagnosisMap
        ref="mapRef"
        :communities="filtered"
        :day-type="dayType"
        :facilities="facilities"
        :workplaces="workplaces"
        :hourlyData="hourlyData"
        :activeLayer="activeLayer"
        :selectedId="selected?.community_id"
        @select-community="selectCommunity"
        @select-facility="selectFacility"
        @select-workplace="selectFacility"
      />

      <DiagnosisTimeline
        v-if="isHourlyLayer(activeLayer)"
        v-model:hour="hour"
      />

      <small v-if="isFacilityLayer(activeLayer)">
        公共设施图层为全市；工作地按行政区筛选。小区属性筛选不适用于设施。
      </small>
    </main>

    <!-- 右侧：详情与统计面板 -->
    <aside>
      <DiagnosisDetail
        v-if="selected"
        :data="selected"
        @close="closeDetail"
        @locate="id => mapRef?.locateCommunity(id)"
      />

      <DiagnosisStatistics
        v-else
        :stats="stats"
        :hourly="hourly"
        :districts="districtStats"
        :scope="scope"
      />
    </aside>

  </div>
</template>

<style scoped>
.diagnosis-page {
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr) 310px;
  gap: 10px;
  height: 100%;
  min-height: 580px;
  background: var(--workspace-bg);
  padding: 10px;
  box-sizing: border-box;
  color: var(--workspace-text);
}

.diagnosis-page aside {
  background: var(--workspace-surface);
  overflow: auto;
  border-radius: 7px;
  min-height: 0;
}

.diagnosis-page main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  min-height: 0;
}

.diagnosis-page main :deep(.diagnosis-map) {
  flex: 1;
  height: auto;
}

.notice {
  padding: 8px;
  background: var(--workspace-surface);
  border-radius: 5px;
  font-size: 13px;
}

.error {
  color: var(--workspace-red);
}

@media (max-width: 1000px) {
  .diagnosis-page {
    grid-template-columns: 180px minmax(0, 1fr) 240px;
  }
}
</style>