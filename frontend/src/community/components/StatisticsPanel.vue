
<script setup>
import { computed } from 'vue'
import StatCard from './StatCard.vue'

const props = defineProps({
  communities: {
    type: Array,
    default: () => []
  }
})

// 判断属性是否具有有效数值
function valid(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
}

// 汇总有效数值
function sum(field) {
  const records = props.communities.filter(
    item => valid(item[field])
  )

  if (!records.length) return null

  return records.reduce(
    (total, item) => total + Number(item[field]), 0
  )
}

// 数据覆盖率
function coverage(field) {
  const total = props.communities.length
  if (!total) return '—'

  const count = props.communities.filter(
    item => valid(item[field])
  ).length

  return `${(count / total * 100).toFixed(1)}%`
}

// 数值格式化
function formatNumber(value) {
  if (value === null) return '—'

  return Math.round(value).toLocaleString('zh-CN')
}

// 核心统计指标
const statistics = computed(() => ({
  count: props.communities.length,
  population: sum('estimated_population'),
  households: sum('estimated_households'),
  parking: sum('estimated_parking')
}))

// 行政区小区数量统计
const districtStats = computed(() => {
  const counts = {}

  props.communities.forEach(item => {
    const name = item.district_name || '未知行政区'
    counts[name] = (counts[name] || 0) + 1
  })

  return Object.entries(counts)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value)
})

const maxDistrictCount = computed(() =>
  Math.max(1, ...districtStats.value.map(item => item.value))
)

// 建成年代统计
const yearStats = computed(() => {
  const groups = [
    { name: '2000年以前', value: 0 },
    { name: '2000—2009年', value: 0 },
    { name: '2010—2015年', value: 0 },
    { name: '2016年及以后', value: 0 },
    { name: '未知', value: 0 }
  ]

  props.communities.forEach(item => {
    const year = Number(item.built_year)

    if (!valid(item.built_year)) groups[4].value++
    else if (year < 2000) groups[0].value++
    else if (year < 2010) groups[1].value++
    else if (year < 2016) groups[2].value++
    else groups[3].value++
  })

  return groups
})

const maxYearCount = computed(() =>
  Math.max(1, ...yearStats.value.map(item => item.value))
)

// 住户数据来源统计
const methodStats = computed(() => {
  const groups = [
    {
      key: 'reported',
      name: '原始记录',
      color: '#459B80',
      value: 0
    },
    {
      key: 'floor_area_estimation',
      name: '面积估算',
      color: '#75b8e2',
      value: 0
    },
    {
      key: 'population_estimation',
      name: '人口反推',
      color: '#D5A052',
      value: 0
    },
    {
      key: 'unavailable',
      name: '数据缺失',
      color: '#B9BEC6',
      value: 0
    }
  ]

  props.communities.forEach(item => {
    const group = groups.find(
      g => g.key === item.household_method
    )

    if (group) group.value++
    else groups[3].value++
  })

  const total = props.communities.length

  return groups.map(group => ({
    ...group,
    percent: total ? group.value / total * 100 : 0
  }))
})

// CSS环形图
const donutBackground = computed(() => {
  if (!props.communities.length) return '#e4eaf0'

  let start = 0

  const segments = methodStats.value.map(item => {
    const end = start + item.percent
    const segment = `${item.color} ${start}% ${end}%`
    start = end
    return segment
  })

  return `conic-gradient(${segments.join(',')})`
})

// 仅对住户和停车位均有效的小区计算整体配比
const parkingRatio = computed(() => {
  const records = props.communities.filter(item =>
    valid(item.estimated_households) &&
    Number(item.estimated_households) > 0 &&
    valid(item.estimated_parking)
  )

  const households = records.reduce(
    (total, item) => total + Number(item.estimated_households), 0
  )

  const parking = records.reduce(
    (total, item) => total + Number(item.estimated_parking), 0
  )

  return households
    ? (parking / households).toFixed(3)
    : '—'
})
</script>

<template>
  <aside class="statistics-panel">
    <h2>小区基础特征统计</h2>

    <div class="scope-label">
      当前筛选范围
    </div>

    <!-- 核心指标 -->
    <div class="stat-grid">
      <StatCard
        title="居民小区数量"
        :value="formatNumber(statistics.count)"
        unit="个"
      />

      <StatCard
        title="估算人口规模"
        :value="formatNumber(statistics.population)"
        unit="人"
        :description="'数据覆盖率 ' + coverage('estimated_population')"
      />

      <StatCard
        title="住户数量"
        :value="formatNumber(statistics.households)"
        unit="户"
        color="var(--workspace-green)"
        :description="'数据覆盖率 ' + coverage('estimated_households')"
      />

      <StatCard
        title="停车资源"
        :value="formatNumber(statistics.parking)"
        unit="个"
        color="var(--workspace-orange)"
        :description="'数据覆盖率 ' + coverage('estimated_parking')"
      />
    </div>

    <!-- 整体停车配置 -->
    <div class="ratio-card">
      <span>整体户均停车位</span>
      <strong>{{ parkingRatio }}</strong>
      <small>个/户</small>
    </div>

    <!-- 行政区统计 -->
    <section class="chart-section">
      <h3>行政区小区数量对比</h3>

      <div v-if="!districtStats.length" class="empty">
        暂无符合条件的小区
      </div>

      <div v-else class="district-chart">
        <div
          v-for="item in districtStats"
          :key="item.name"
          class="bar-row"
        >
          <span class="bar-label" :title="item.name">
            {{ item.name }}
          </span>

          <div class="bar-track">
            <div
              class="bar-fill"
              :style="{
                width: item.value / maxDistrictCount * 100 + '%'
              }"
            ></div>
          </div>

          <span class="bar-value">{{ item.value }}</span>
        </div>
      </div>
    </section>

    <!-- 建成年代统计 -->
    <section class="chart-section">
      <h3>小区建成年代分布</h3>

      <div class="year-chart">
        <div
          v-for="item in yearStats"
          :key="item.name"
          class="year-column"
        >
          <div class="column-value">{{ item.value }}</div>

          <div class="column-track">
            <div
              class="column-fill"
              :style="{
                height: item.value / maxYearCount * 100 + '%'
              }"
            ></div>
          </div>

          <div class="column-label">{{ item.name }}</div>
        </div>
      </div>
    </section>

    <!-- 数据来源统计 -->
    <section class="chart-section">
      <h3>住户数量数据来源</h3>

      <div class="donut-layout">
        <div
          class="donut"
          :style="{ background: donutBackground }"
        >
          <div class="donut-center">
            <strong>{{ statistics.count }}</strong>
            <span>小区数量</span>
          </div>
        </div>

        <div class="donut-legend">
          <div
            v-for="item in methodStats"
            :key="item.key"
            class="legend-row"
          >
            <span
              class="legend-dot"
              :style="{ background: item.color }"
            ></span>

            <span>{{ item.name }}</span>

            <strong>{{ item.percent.toFixed(1) }}%</strong>
          </div>
        </div>
      </div>
    </section>

    <div class="statistics-note">
      各项指标基于当前筛选结果计算。
      缺失值不计入数值汇总，估算结果不等同于实际调查值。
    </div>
  </aside>
</template>

<style scoped>
.statistics-panel {
  width: 310px;
  height: 100%;
  flex-shrink: 0;
  padding: 18px;
  background: var(--workspace-surface);
  border-radius: 8px;
  overflow-y: auto;
  color: var(--workspace-text);
}

h2 {
  font-size: 16px;
  margin: 0 0 8px;
  color: var(--workspace-text);
}

.scope-label {
  font-size: 11px;
  color: var(--workspace-text-soft);
  margin-bottom: 16px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}

.ratio-card {
  display: flex;
  align-items: baseline;
  gap: 7px;
  padding: 13px 10px;
  margin-top: 12px;
  background: var(--workspace-surface-soft);
  border-radius: 5px;
  font-size: 12px;
}

.ratio-card strong {
  margin-left: auto;
  font-size: 22px;
  color: var(--workspace-accent);
}

.ratio-card small {
  font-size: 10px;
  color: var(--workspace-text-soft);
}

.chart-section {
  margin-top: 22px;
  padding-top: 15px;
  border-top: 1px solid var(--workspace-line);
}

.chart-section h3 {
  font-size: 13px;
  margin: 0 0 15px;
  color: var(--workspace-text);
}

.bar-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 11px 0;
  font-size: 11px;
}

.bar-label {
  width: 65px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex-shrink: 0;
}

.bar-track {
  flex: 1;
  height: 12px;
  background: var(--workspace-surface-soft);
  border-radius: 2px;
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  background: var(--workspace-accent);
  border-radius: 2px;
  transition: width .25s ease;
}

.bar-value {
  width: 30px;
  text-align: right;
  color: var(--workspace-text-soft);
}

.year-chart {
  display: flex;
  gap: 9px;
  justify-content: space-between;
}

.year-column {
  flex: 1;
  min-width: 0;
  text-align: center;
}

.column-value {
  font-size: 11px;
  margin-bottom: 6px;
}

.column-track {
  height: 100px;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: var(--workspace-surface-raised);
}

.column-fill {
  width: 65%;
  background: var(--workspace-accent);
  border-radius: 3px 3px 0 0;
  transition: height .25s ease;
}

.column-label {
  font-size: 9px;
  line-height: 1.5;
  margin-top: 8px;
  color: var(--workspace-text-soft);
}

.donut-layout {
  display: flex;
  align-items: center;
  gap: 12px;
}

.donut {
  width: 105px;
  height: 105px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.donut-center {
  width: 75px;
  height: 75px;
  background: var(--workspace-surface);
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.donut-center strong {
  font-size: 21px;
  color: var(--workspace-text);
}

.donut-center span {
  font-size: 10px;
  color: var(--workspace-text-soft);
}

.donut-legend {
  flex: 1;
  min-width: 0;
}

.legend-row {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 9px 0;
  font-size: 10px;
}

.legend-row strong {
  margin-left: auto;
}

.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex-shrink: 0;
}

.empty {
  padding: 20px 0;
  font-size: 12px;
  text-align: center;
  color: var(--workspace-text-soft);
}

.statistics-note {
  margin-top: 20px;
  padding: 10px;
  background: var(--workspace-surface-raised);
  border-radius: 5px;
  font-size: 11px;
  line-height: 1.8;
  color: var(--workspace-text-soft);
}
</style>
