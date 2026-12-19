<script setup>
import {
  ref,
  computed,
  watch,
  onMounted
} from 'vue'

import MapView from '../components/MapView.vue'
import BalanceFilter from '../components/BalanceFilter.vue'
import BalanceStatistics from '../components/BalanceStatistics.vue'
import BalanceDetail from '../components/BalanceDetail.vue'

import {
  USE_MOCK,
  getDistricts,
  getCommunityBalances
} from '../api/community.js'

// ========================================
// 1. 页面状态
// ========================================

const communities = ref([])
const districts = ref([])

const loading = ref(false)
const error = ref('')

const mapRef = ref(null)
const selectedCommunity = ref(null)

const activeLayer = ref('home_satisfaction')

// ========================================
// 2. 筛选条件
// ========================================

function defaultFilters() {
  return {
    keyword: '',
    district: 'all',
    status: 'all',
    satisfaction: 'all',
    gap: 'all'
  }
}

const filters = ref(defaultFilters())

// ========================================
// 3. 加载供需测算数据
// ========================================

async function loadData() {
  loading.value = true
  error.value = ''
  selectedCommunity.value = null

  try {
    const [
      districtData,
      balanceData
    ] = await Promise.all([
      getDistricts(),
      getCommunityBalances()
    ])

    districts.value = districtData
    communities.value = balanceData

  } catch (err) {
    console.error('供需数据加载失败：', err)

    error.value =
      '小区充电供需数据加载失败，请检查数据接口。'

  } finally {
    loading.value = false
  }
}

onMounted(loadData)

// ========================================
// 4. 数值有效性判断
// ========================================

function isValid(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
}

// ========================================
// 5. 满足率筛选
// ========================================

function matchSatisfaction(value, range) {
  if (range === 'all') return true

  const valid = isValid(value)
    && Number(value) >= 0
    && Number(value) <= 1

  if (range === 'unknown') return !valid
  if (!valid) return false

  const v = Math.round(Number(value) * 1e10) / 1e10

  switch (range) {
    case 'below20':
      return v < 0.2

    case '20_40':
      return v >= 0.2 && v < 0.4

    case '40_60':
      return v >= 0.4 && v < 0.6

    case '60_80':
      return v >= 0.6 && v < 0.8

    case 'above80':
      return v >= 0.8

    default:
      return false
  }
}

// ========================================
// 6. 充电缺口筛选
// ========================================

function matchGap(value, range) {
  if (range === 'all') return true

  const valid = isValid(value)
    && Number(value) >= 0

  if (range === 'unknown') return !valid
  if (!valid) return false

  const v = Number(value)

  switch (range) {
    case 'below100':
      return v < 100

    case '100_200':
      return v >= 100 && v < 200

    case '200_400':
      return v >= 200 && v < 400

    case '400_600':
      return v >= 400 && v < 600

    case 'above600':
      return v >= 600

    default:
      return false
  }
}

// ========================================
// 7. 多条件联合筛选
// ========================================

const filteredCommunities = computed(() => {
  const current = filters.value

  const keyword = String(
    current.keyword || ''
  ).trim().toLowerCase()

  return communities.value.filter(item => {

    // 1. 小区名称搜索
    if (keyword) {
      const name = String(
        item.community_name || ''
      ).toLowerCase()

      if (!name.includes(keyword)) {
        return false
      }
    }

    // 2. 行政区筛选
    if (
      current.district !== 'all' &&
      String(item.district_id) !==
      String(current.district)
    ) {
      return false
    }

    // 3. 供需状态筛选
    if (
      current.status !== 'all' &&
      item.balance_status !== current.status
    ) {
      return false
    }

    // 4. 内部需求满足率筛选
    if (
      !matchSatisfaction(
        item.home_satisfaction,
        current.satisfaction
      )
    ) {
      return false
    }

    // 5. 内部充电缺口筛选
    if (
      !matchGap(
        item.home_gap,
        current.gap
      )
    ) {
      return false
    }

    return true
  })
})

// ========================================
// 8. 地图与详情面板联动
// ========================================

function selectCommunity(item) {
  selectedCommunity.value = item
}

function closeDetail() {
  selectedCommunity.value = null
}

function locateCommunity(id) {
  mapRef.value?.locateCommunity(id)
}

// 筛选后自动清理不在当前范围内的小区
watch(filteredCommunities, items => {
  if (!selectedCommunity.value) {
    return
  }

  const selected = items.find(item =>
    String(item.community_id) ===
    String(selectedCommunity.value.community_id)
  )

  selectedCommunity.value = selected || null
})

// ========================================
// 9. 重置筛选条件
// ========================================

function resetFilters() {
  filters.value = defaultFilters()

  activeLayer.value = 'home_satisfaction'

  selectedCommunity.value = null

  mapRef.value?.resetView()
}
</script>

<template>
  <div class="balance-page">

    <!-- 模块标题 -->
    <div class="module-header">

      <div>
        <h2>小区充电供需测算</h2>

        <p>
          新能源汽车保有量估算 ·
          内部充电供给测算 ·
          供需平衡与外溢需求分析
        </p>
      </div>

      <span
        class="mock-tag"
        :class="{ 'database-tag': !USE_MOCK }"
      >
        {{ USE_MOCK ? '模拟数据模式' : '数据库模型估算' }}
      </span>

    </div>

    <!-- 加载状态 -->
    <div
      v-if="loading"
      class="state-panel"
    >
      正在加载小区充电供需测算数据……
    </div>

    <!-- 错误状态 -->
    <div
      v-else-if="error"
      class="state-panel"
    >

      <p>{{ error }}</p>

      <button
        class="retry-button"
        @click="loadData"
      >
        重新加载
      </button>

    </div>

    <!-- 主体三栏布局 -->
    <div
      v-else
      class="balance-layout"
    >

      <!-- 左侧：供需筛选 -->
      <BalanceFilter
        v-model:filters="filters"
        v-model:activeLayer="activeLayer"
        :districts="districts"
        :total-count="communities.length"
        :filtered-count="filteredCommunities.length"
        @reset="resetFilters"
      />

      <!-- 中央：供需专题地图 -->
      <div class="map-wrapper">

        <MapView
          ref="mapRef"
          :communities="filteredCommunities"
          :active-layer="activeLayer"
          :selected-id="
            selectedCommunity?.community_id ?? null
          "
          @select-community="selectCommunity"
        />

      </div>

      <!-- 右侧：统计与详情 -->
      <div class="right-panel">

        <BalanceDetail
          v-if="selectedCommunity"
          :community="selectedCommunity"
          @close="closeDetail"
          @locate="locateCommunity"
        />

        <BalanceStatistics
          v-else
          :communities="filteredCommunities"
        />

      </div>

    </div>

  </div>
</template>

<style scoped>
.balance-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-height: 0;
  gap: 12px;
  box-sizing: border-box;
}

.module-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
  gap: 15px;
  padding: 12px 18px;
  border-radius: 8px;
  background: var(--workspace-surface);
}

.module-header h2 {
  margin: 0 0 6px;
  font-size: 20px;
  color: var(--workspace-text);
}

.module-header p {
  margin: 0;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.mock-tag {
  flex-shrink: 0;
  padding: 6px 10px;
  border: 1px solid var(--community-warning-line);
  border-radius: 4px;
  background: var(--community-warning-bg);
  color: var(--workspace-orange);
  font-size: 12px;
}

.database-tag {
  background: var(--community-success-bg);
  color: var(--workspace-green);
  border: 1px solid var(--community-success-line);
}

.balance-layout {
  display: flex;
  flex: 1;
  min-height: 0;
  min-width: 0;
  gap: 12px;
}

.map-wrapper {
  flex: 1;
  min-width: 0;
  min-height: 0;
  height: 100%;
}

.right-panel {
  width: 310px;
  height: 100%;
  min-height: 0;
  flex-shrink: 0;
  overflow: hidden;
  border-radius: 8px;
  background: var(--workspace-surface);
}

.state-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--workspace-surface);
  color: var(--workspace-text-soft);
  font-size: 14px;
}

.retry-button {
  padding: 9px 20px;
  border: none;
  border-radius: 5px;
  background: var(--community-primary);
  color: #ffffff;
  cursor: pointer;
}

.retry-button:hover {
  background: var(--community-primary);
}
</style>