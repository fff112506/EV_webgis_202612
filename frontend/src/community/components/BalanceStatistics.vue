
<script setup>
import { computed } from 'vue'

import {
  getFilteredBalanceSummary
} from '../api/community.js'

// ========================================
// 1. 接收当前筛选结果
// ========================================

const props = defineProps({
  communities: {
    type: Array,
    default: () => []
  }
})

// 复用统一统计接口
const stats = computed(() =>
  getFilteredBalanceSummary(props.communities)
)

// ========================================
// 2. 数值格式化
// ========================================

function formatNumber(value, digits = 0) {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(Number(value))
  ) {
    return '—'
  }

  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  })
}

function formatEnergy(value) {
  return formatNumber(value / 10000, 2)
}

function formatPercent(value) {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(Number(value))
  ) {
    return '—'
  }

  return `${(value * 100).toFixed(2)}%`
}

function barWidth(value, total) {
  if (
    !Number.isFinite(value) ||
    !Number.isFinite(total) ||
    total <= 0
  ) {
    return '0%'
  }

  return `${Math.max(
    0,
    Math.min(100, value / total * 100)
  )}%`
}

// ========================================
// 3. 核心统计卡片
// ========================================

const cards = computed(() => [
  {
    title: '新能源汽车',
    value: formatNumber(stats.value.estimated_nev),
    unit: '辆',
    color: 'var(--workspace-accent)'
  },
  {
    title: '私人充电桩',
    value: formatNumber(stats.value.private_chargers),
    unit: '个',
    color: 'var(--workspace-green)'
  },
  {
    title: '日均充电总需求',
    value: formatEnergy(stats.value.total_demand),
    unit: '万kWh/日',
    color: '#b4a0eb'
  },
  {
    title: '内部充电缺口',
    value: formatEnergy(stats.value.home_gap),
    unit: '万kWh/日',
    color: 'var(--workspace-red)'
  }
])

// ========================================
// 4. 核心供需比率
// ========================================

const ratioIndicators = computed(() => [
  {
    name: '内部需求满足率',
    value: stats.value.home_satisfaction,
    color: 'var(--workspace-green)'
  },
  {
    name: '私人充电桩覆盖率',
    value: stats.value.charger_coverage,
    color: '#75b8e2'
  },
  {
    name: '外部充电依赖率',
    value: stats.value.external_dependency,
    color: 'var(--workspace-orange)'
  }
])

// ========================================
// 5. 需求与供给对比
// ========================================

const energyIndicators = computed(() => [
  {
    name: '日均充电总需求',
    value: stats.value.total_demand,
    color: '#b4a0eb'
  },
  {
    name: '内部充电需求',
    value: stats.value.home_demand,
    color: '#75b8e2'
  },
  {
    name: '内部已满足需求',
    value: stats.value.home_supply,
    color: 'var(--workspace-green)'
  },
  {
    name: '内部充电缺口',
    value: stats.value.home_gap,
    color: 'var(--workspace-red)'
  },
  {
    name: '外部充电需求',
    value: stats.value.external_demand,
    color: 'var(--workspace-orange)'
  }
])

// ========================================
// 6. 充电需求构成
// ========================================

const demandComposition = computed(() => {
  const total = stats.value.total_demand

  const items = [
    {
      name: '内部已满足需求',
      value: stats.value.home_supply,
      color: 'var(--workspace-green)'
    },
    {
      name: '被动外溢需求',
      value: stats.value.forced_external_demand,
      color: 'var(--workspace-red)'
    },
    {
      name: '主动外部需求',
      value: stats.value.voluntary_external_demand,
      color: '#75b8e2'
    }
  ]

  return items.map(item => ({
    ...item,
    ratio: total > 0
      ? item.value / total
      : 0
  }))
})

// 使用CSS渐变绘制环形图
// 不需要额外安装ECharts
const donutBackground = computed(() => {
  if (stats.value.total_demand <= 0) {
    return 'var(--workspace-surface-soft)'
  }

  let start = 0

  const segments = demandComposition.value.map(item => {
    const end = Math.min(
      100,
      start + item.ratio * 100
    )

    const segment =
      `${item.color} ${start}% ${end}%`

    start = end

    return segment
  })

  return `conic-gradient(${segments.join(', ')})`
})

// ========================================
// 7. 供需状态分布
// ========================================

const statusDistribution = computed(() => {
  const counts = stats.value.status_counts

  return [
    {
      name: '供给充足',
      count: counts.sufficient,
      color: 'var(--workspace-green)'
    },
    {
      name: '基本满足',
      count: counts.moderate,
      color: '#91c4aa'
    },
    {
      name: '供给不足',
      count: counts.insufficient,
      color: '#e8a855'
    },
    {
      name: '严重不足',
      count: counts.severe,
      color: 'var(--workspace-red)'
    },
    {
      name: '无内部需求',
      count: counts.no_demand,
      color: '#91a7b8'
    },
    {
      name: '数据不可用',
      count: counts.unavailable,
      color: '#aab4bd'
    }
  ]
})

// ========================================
// 8. 行政区充电缺口汇总
// ========================================

const districtStatistics = computed(() => {
  const result = new Map()

  props.communities.forEach(item => {
    if (item.balance_available !== true) {
      return
    }

    const key = item.district_id == null
      ? 'unknown'
      : String(item.district_id)

    if (!result.has(key)) {
      result.set(key, {
        id: key,
        name: item.district_name || '未知行政区',
        count: 0,
        homeDemand: 0,
        homeSupply: 0,
        homeGap: 0,
        externalDemand: 0
      })
    }

    const district = result.get(key)

    district.count += 1

    district.homeDemand +=
      Number(item.home_demand) || 0

    district.homeSupply +=
      Number(item.home_supply) || 0

    district.homeGap +=
      Number(item.home_gap) || 0

    district.externalDemand +=
      Number(item.external_demand) || 0
  })

  return Array.from(result.values())
    .map(item => ({
      ...item,
      satisfaction: item.homeDemand > 0
        ? item.homeSupply / item.homeDemand
        : null
    }))
    .sort((a, b) => b.homeGap - a.homeGap)
})

const maxDistrictGap = computed(() =>
  Math.max(
    0,
    ...districtStatistics.value.map(
      item => item.homeGap
    )
  )
)
</script>

<template>
  <aside class="balance-statistics">

    <!-- 面板标题 -->
    <div class="panel-header">
      <h3>小区充电供需统计</h3>

      <p>
        当前筛选范围 ·
        {{ stats.valid_count }} 个有效小区
      </p>
    </div>

    <!-- 无有效数据 -->
    <div
      v-if="stats.valid_count === 0"
      class="empty-state"
    >
      当前筛选范围内暂无有效供需测算数据。
    </div>

    <template v-else>

      <!-- 核心统计卡片 -->
      <div class="stat-grid">

        <div
          v-for="item in cards"
          :key="item.title"
          class="stat-card"
        >
          <div class="stat-label">
            {{ item.title }}
          </div>

          <div
            class="stat-value"
            :style="{ color: item.color }"
          >
            {{ item.value }}
          </div>

          <div class="stat-unit">
            {{ item.unit }}
          </div>
        </div>

      </div>

      <!-- 核心供需比率 -->
      <section class="stat-section">

        <h4>核心供需指标</h4>

        <div
          v-for="item in ratioIndicators"
          :key="item.name"
          class="bar-item"
        >
          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong
              :style="{ color: item.color }"
            >
              {{ formatPercent(item.value) }}
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(item.value, 1),
                backgroundColor: item.color
              }"
            ></div>

          </div>
        </div>

      </section>

      <!-- 需求与供给对比 -->
      <section class="stat-section">

        <h4>充电需求与供给对比</h4>

        <div
          v-for="item in energyIndicators"
          :key="item.name"
          class="bar-item"
        >
          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong>
              {{ formatEnergy(item.value) }}
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.value,
                  stats.total_demand
                ),
                backgroundColor: item.color
              }"
            ></div>

          </div>
        </div>

        <div class="chart-unit">
          单位：万 kWh/日
        </div>

        <!-- 区分容量与实际满足需求 -->
        <div class="capacity-note">

          <span>内部理论有效容量</span>

          <strong>
            {{ formatEnergy(stats.effective_capacity) }}
            万kWh/日
          </strong>

          <p>
            有效容量受私人充电桩服务对象限制，
            不等于实际能够满足的充电需求。
          </p>

        </div>

      </section>

      <!-- 充电需求构成 -->
      <section class="stat-section">

        <h4>充电需求构成</h4>

        <div class="composition-chart">

          <div
            class="donut"
            :style="{
              background: donutBackground
            }"
          >
            <div class="donut-center">

              <strong>
                {{ formatEnergy(stats.total_demand) }}
              </strong>

              <span>万kWh/日</span>

            </div>
          </div>

          <div class="donut-legend">

            <div
              v-for="item in demandComposition"
              :key="item.name"
              class="composition-item"
            >

              <div class="composition-name">

                <span
                  class="legend-dot"
                  :style="{
                    backgroundColor: item.color
                  }"
                ></span>

                {{ item.name }}

              </div>

              <strong>
                {{
                  stats.total_demand > 0
                    ? formatPercent(item.ratio)
                    : '—'
                }}
              </strong>

            </div>

          </div>

        </div>

      </section>

      <!-- 供需状态分布 -->
      <section class="stat-section">

        <h4>小区供需状态分布</h4>

        <div
          v-for="item in statusDistribution"
          :key="item.name"
          class="bar-item"
        >

          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong>
              {{ item.count }} 个
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.count,
                  stats.community_count
                ),
                backgroundColor: item.color
              }"
            ></div>

          </div>

        </div>

      </section>

      <!-- 行政区充电缺口 -->
      <section class="stat-section">

        <h4>各行政区内部充电缺口</h4>

        <div class="section-description">
          按当前筛选范围内的充电缺口降序排列
        </div>

        <div
          v-for="item in districtStatistics"
          :key="item.id"
          class="district-item"
        >

          <div class="bar-header">

            <span class="district-name">
              {{ item.name }}
            </span>

            <strong>
              {{ formatEnergy(item.homeGap) }}
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.homeGap,
                  maxDistrictGap
                ),
                backgroundColor: '#cd5548'
              }"
            ></div>

          </div>

          <div class="district-meta">

            <span>
              {{ item.count }} 个小区
            </span>

            <span>
              满足率
              {{ formatPercent(item.satisfaction) }}
            </span>

          </div>

        </div>

        <div class="chart-unit">
          单位：万 kWh/日
        </div>

      </section>

    </template>

    <!-- 数据覆盖说明 -->
    <div class="panel-note">

      <div>
        有效测算：
        {{ stats.valid_count }}
        /
        {{ stats.community_count }}
        个小区
      </div>

      <div>
        不可用记录：
        {{ stats.unavailable_count }} 个
      </div>

      <p>
        当前统计为模型估算结果。
        区域满足率采用供给总量与需求总量之比，
        而非各小区满足率的简单平均。
      </p>

    </div>

  </aside>
</template>

<style scoped>
.balance-statistics {
  width: 310px;
  height: 100%;
  min-height: 0;
  flex-shrink: 0;
  overflow-y: auto;
  box-sizing: border-box;
  padding: 18px;
  border-radius: 8px;
  background: var(--workspace-surface);
  color: var(--workspace-text);
}

/* 面板标题 */
.panel-header {
  margin-bottom: 18px;
}

.panel-header h3 {
  margin: 0 0 8px;
  font-size: 17px;
  color: var(--workspace-text);
}

.panel-header p {
  margin: 0;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

/* 核心统计卡片 */
.stat-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}

.stat-card {
  min-width: 0;
  padding: 13px 10px;
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  background: var(--workspace-surface-soft);
}

.stat-label {
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.stat-value {
  font-size: 23px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  letter-spacing: -0.6px;
}

.stat-unit {
  margin-top: 6px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

/* 统计区域 */
.stat-section {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--workspace-line);
}

.stat-section h4 {
  margin: 0 0 17px;
  padding-left: 8px;
  border-left: 3px solid var(--workspace-accent);
  font-size: 14px;
  color: var(--workspace-text);
}

.section-description {
  margin-bottom: 15px;
  font-size: 11px;
  color: var(--workspace-text-soft);
  line-height: 1.6;
}

/* 条形统计图 */
.bar-item {
  margin-bottom: 14px;
}

.bar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 7px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.bar-header strong {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--workspace-text);
  font-variant-numeric: tabular-nums;
}

.bar-track {
  width: 100%;
  height: 9px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--workspace-surface-soft);
}

.bar-fill {
  height: 100%;
  border-radius: 3px;
  transition: width 0.25s ease;
}

.chart-unit {
  margin-top: 8px;
  text-align: right;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

/* 容量说明 */
.capacity-note {
  margin-top: 15px;
  padding: 12px;
  border-radius: 5px;
  background: var(--workspace-surface-soft);
}

.capacity-note span {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

.capacity-note strong {
  color: var(--workspace-green);
  font-size: 15px;
}

.capacity-note p {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--workspace-text-soft);
  line-height: 1.7;
}

/* 环形图 */
.composition-chart {
  display: flex;
  align-items: center;
  gap: 12px;
}

.donut {
  position: relative;
  width: 108px;
  height: 108px;
  flex-shrink: 0;
  border-radius: 50%;
}

.donut-center {
  position: absolute;
  inset: 15px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--workspace-surface);
}

.donut-center strong {
  font-size: 18px;
  color: var(--workspace-text);
}

.donut-center span {
  margin-top: 3px;
  font-size: 9px;
  color: var(--workspace-text-soft);
}

.donut-legend {
  flex: 1;
  min-width: 0;
}

.composition-item {
  margin-bottom: 10px;
}

.composition-name {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 3px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

.composition-item strong {
  padding-left: 13px;
  font-size: 13px;
  color: var(--workspace-text);
}

.legend-dot {
  width: 8px;
  height: 8px;
  flex-shrink: 0;
  border-radius: 50%;
}

/* 行政区统计 */
.district-item {
  margin-bottom: 17px;
}

.district-name {
  min-width: 0;
  overflow-wrap: anywhere;
}

.district-meta {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  margin-top: 6px;
  font-size: 10px;
  color: var(--workspace-text-soft);
}

/* 数据说明 */
.panel-note {
  margin-top: 20px;
  padding: 12px;
  border-radius: 5px;
  background: var(--workspace-surface-raised);
  font-size: 11px;
  color: var(--workspace-text-soft);
  line-height: 1.9;
}

.panel-note p {
  margin: 8px 0 0;
}

.empty-state {
  padding: 24px 12px;
  border-radius: 6px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text-soft);
  font-size: 13px;
  line-height: 1.8;
  text-align: center;
}
</style>
