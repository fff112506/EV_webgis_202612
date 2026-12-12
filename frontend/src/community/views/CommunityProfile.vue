
<script setup>
import {
  ref,
  computed,
  watch,
  onMounted
} from 'vue'

import MapView from '../components/MapView.vue'
import FilterPanel from '../components/FilterPanel.vue'
import StatisticsPanel from '../components/StatisticsPanel.vue'
import CommunityDetail from '../components/CommunityDetail.vue'

import {
  getDistricts,
  getCommunities,
  USE_PROFILE_MOCK
} from '../api/community.js'

// ==============================
// 1. 页面基础状态
// ==============================

const districts = ref([])
const communities = ref([])

const loading = ref(true)
const errorMessage = ref('')

const mapRef = ref(null)
const selectedCommunity = ref(null)

const activeLayer = ref('distribution')

// 默认筛选条件
function defaultFilters() {
  return {
    keyword: '',
    district: 'all',
    year: 'all',
    size: 'all',
    method: 'all'
  }
}

const filters = ref(defaultFilters())

// ==============================
// 2. 数据加载
// ==============================

async function loadData() {
  loading.value = true
  errorMessage.value = ''

  try {
    const [districtData, communityData] =
      await Promise.all([
        getDistricts(),
        getCommunities()
      ])

    districts.value = districtData
    communities.value = communityData

  } catch (error) {
    errorMessage.value =
      error.message || '小区数据加载失败'
  } finally {
    loading.value = false
  }
}

// ==============================
// 3. 属性筛选逻辑
// ==============================

function validNumber(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
}

// 建成年代分组
function getYearGroup(year) {
  if (!validNumber(year)) return 'unknown'

  year = Number(year)

  if (year < 2000) return 'before2000'
  if (year < 2010) return '2000_2009'
  if (year < 2016) return '2010_2015'

  return 'after2016'
}

// 住户规模分组
function getSizeGroup(households) {
  if (!validNumber(households)) return 'unknown'

  households = Number(households)

  if (households < 0) return 'unknown'
  if (households < 200) return 'small'
  if (households < 500) return 'medium'
  if (households < 1000) return 'large'

  return 'extra_large'
}

// 综合筛选结果
const filteredCommunities = computed(() => {
  const f = filters.value
  const keyword = f.keyword.trim().toLowerCase()

  return communities.value.filter(item => {

    // 小区名称搜索
    if (keyword) {
      const name = String(
        item.community_name || ''
      ).toLowerCase()

      if (!name.includes(keyword)) {
        return false
      }
    }

    // 行政区筛选
    if (
      f.district !== 'all' &&
      String(item.district_id) !== String(f.district)
    ) {
      return false
    }

    // 建成年代筛选
    if (
      f.year !== 'all' &&
      getYearGroup(item.built_year) !== f.year
    ) {
      return false
    }

    // 住户规模筛选
    if (
      f.size !== 'all' &&
      getSizeGroup(item.estimated_households) !== f.size
    ) {
      return false
    }

    // 住户数据来源筛选
    if (
      f.method !== 'all' &&
      item.household_method !== f.method
    ) {
      return false
    }

    return true
  })
})

// ==============================
// 4. 地图与详情联动
// ==============================

function selectCommunity(community) {
  selectedCommunity.value = community
}

function closeDetail() {
  selectedCommunity.value = null
}

function locateCommunity(id) {
  mapRef.value?.locateCommunity(id)
}

// 当前选中小区编号
const selectedId = computed(() =>
  selectedCommunity.value?.community_id ?? null
)

// 筛选后，如果选中小区已不在结果中，关闭详情
watch(filteredCommunities, records => {
  if (!selectedCommunity.value) return

  const exists = records.some(item =>
    String(item.community_id) ===
    String(selectedCommunity.value.community_id)
  )

  if (!exists) {
    selectedCommunity.value = null
  }
})

// 重置全部筛选条件
function resetFilters() {
  filters.value = defaultFilters()
  activeLayer.value = 'distribution'
  selectedCommunity.value = null

  mapRef.value?.resetView()
}

// 页面初始化
onMounted(loadData)
</script>

<template>
  <div class="profile-page">

    <!-- 模块信息栏 -->
    <div class="profile-toolbar">
      <div class="toolbar-heading">
        <h2>小区基础特征分析</h2>

        <span class="toolbar-subtitle">
          人口规模 · 住户特征 · 停车资源
        </span>
      </div>

      <div class="toolbar-right">
        <span class="record-count">
          已加载 {{ communities.length }} 个小区
        </span>

        <span
          v-if="USE_PROFILE_MOCK"
          class="mock-badge"
        >
          本地模拟数据
        </span>

        <span v-else class="real-badge">
          数据库模式
        </span>
      </div>
    </div>

    <!-- 数据加载状态 -->
    <div v-if="loading" class="page-message">
      <div class="loading-spinner"></div>
      正在加载小区基础数据……
    </div>

    <!-- 数据加载失败 -->
    <div v-else-if="errorMessage" class="page-message">
      <h3>数据加载失败</h3>

      <p>{{ errorMessage }}</p>

      <button
        class="retry-button"
        @click="loadData"
      >
        重新加载
      </button>
    </div>

    <!-- 三栏业务布局 -->
    <div v-else class="profile-content">

      <!-- 左侧筛选 -->
      <FilterPanel
        :districts="districts"
        v-model:filters="filters"
        v-model:activeLayer="activeLayer"
        :total-count="communities.length"
        :filtered-count="filteredCommunities.length"
        @reset="resetFilters"
      />

      <!-- 中央地图 -->
      <div class="map-region">

        <MapView
          ref="mapRef"
          :communities="filteredCommunities"
          :active-layer="activeLayer"
          :selected-id="selectedId"
          @select-community="selectCommunity"
        />

        <div
          v-if="filteredCommunities.length === 0"
          class="empty-map-message"
        >
          暂无符合当前筛选条件的小区
        </div>

      </div>

      <!-- 右侧分析区域 -->
      <div class="analysis-region">

        <!-- 选中小区时展示详情 -->
        <CommunityDetail
          v-if="selectedCommunity"
          :community="selectedCommunity"
          @close="closeDetail"
          @locate="locateCommunity"
        />

        <!-- 未选中小区时展示总体统计 -->
        <StatisticsPanel
          v-else
          :communities="filteredCommunities"
        />

      </div>

    </div>

  </div>
</template>

<style scoped>
.profile-page {
  width: 100%;
  height: 100%;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: var(--workspace-bg);
  color: var(--workspace-text);
}

.profile-toolbar {
  min-height: 62px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 15px;
  padding: 10px 18px;
  background: var(--workspace-surface);
  border-bottom: 1px solid var(--workspace-line);
}

.toolbar-heading {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 12px;
}

.toolbar-heading h2 {
  margin: 0;
  font-size: 19px;
  color: var(--workspace-text);
}

.toolbar-subtitle {
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.record-count {
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.mock-badge {
  padding: 6px 10px;
  background: var(--community-warning-bg);
  color: var(--workspace-orange);
  border: 1px solid var(--community-warning-line);
  border-radius: 4px;
  font-size: 11px;
}

.real-badge {
  padding: 6px 10px;
  background: var(--community-success-bg);
  color: var(--workspace-green);
  border-radius: 4px;
  font-size: 11px;
}

.profile-content {
  display: flex;
  flex: 1;
  min-height: 0;
  min-width: 0;
  gap: 12px;
  padding: 12px;
  overflow: hidden;
}

.map-region {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  height: 100%;
}

.analysis-region {
  width: 310px;
  height: 100%;
  flex-shrink: 0;
  min-height: 0;
}

.analysis-region :deep(.statistics-panel) {
  width: 100%;
}

.empty-map-message {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  padding: 15px 20px;
  background: var(--workspace-surface);
  color: var(--workspace-text-soft);
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  box-shadow: 0 3px 15px rgba(0, 0, 0, .28);
  font-size: 13px;
  white-space: nowrap;
  pointer-events: none;
}

.page-message {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  color: var(--workspace-text-soft);
  font-size: 14px;
}

.loading-spinner {
  width: 30px;
  height: 30px;
  border: 3px solid var(--workspace-line);
  border-top-color: var(--workspace-accent);
  border-radius: 50%;
  animation: spin .8s linear infinite;
}

.retry-button {
  width: auto;
  padding: 10px 22px;
  background: var(--community-primary);
  color: white;
  border: none;
  border-radius: 5px;
  cursor: pointer;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 1200px) {
  .analysis-region {
    width: 280px;
  }

  .toolbar-subtitle {
    display: none;
  }
}
</style>
