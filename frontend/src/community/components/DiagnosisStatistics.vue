<script setup>
import { computed } from 'vue'
import {
  DIAGNOSIS_TYPES,
  formatNumber,
  formatPercent
} from '../utils/diagnosisModel.js'

// ========================================
// 1. 组件属性
// ========================================

const p = defineProps({
  stats: Object,
  hourly: Array,
  districts: Array,
  scope: String
})

// ========================================
// 2. 统计卡片与多场景需求构成
// ========================================

const cards = computed(() => [
  ['小区数量', p.stats.community_count],
  ['公共依赖度', formatPercent(p.stats.public_dependency)],
  ['1km覆盖率', formatPercent(p.stats.coverage_1000m)],
  ['覆盖约束', p.stats.status_counts?.coverage_constraint || 0],
  ['公共需求(kWh/日)', formatNumber(p.stats.public_demand, 0)],
  ['最近距离(m)', formatNumber(p.stats.avg_nearest_distance, 0)]
])

const shares = computed(() => [
  ['居住地服务', p.stats.home_share, '#438b73'],
  ['工作地潜在服务', p.stats.work_share, '#568bb5'],
  ['公共充电需求', p.stats.public_dependency, '#d5a05b']
])

// ========================================
// 3. 24小时负荷折线图计算
// ========================================

const series = [
  ['home_served', '#438b73'],
  ['work_served', '#568bb5'],
  ['public_demand', '#d5a05b']
]

const max = computed(() =>
  Math.max(
    1,
    ...p.hourly.flatMap(r =>
      series.map(s => Number(r[s[0]]) || 0)
    )
  )
)

function points(key) {
  return p.hourly
    .map(r => {
      const x = 30 + (Number(r.charging_hour) * 240) / 23
      const y = 125 - ((Number(r[key]) || 0) / max.value) * 105
      return `${x},${y}`
    })
    .join(' ')
}
</script>

<template>
  <section class="stats">

    <!-- 筛选结果统计 -->
    <h3>筛选结果统计</h3>

    <div class="cards">
      <div
        v-for="c in cards"
        :key="c[0]"
      >
        <small>{{ c[0] }}</small>
        <strong>{{ c[1] }}</strong>
      </div>
    </div>

    <!-- 多场景需求构成 -->
    <h3>多场景需求构成</h3>

    <div
      v-for="s in shares"
      :key="s[0]"
      class="metric"
    >
      <span>{{ s[0] }} · {{ formatPercent(s[1]) }}</span>

      <div class="track">
        <i
          :style="{
            width: Math.max(0, Math.min(100, (s[1] || 0) * 100)) + '%',
            background: s[2]
          }"
        ></i>
      </div>
    </div>

    <!-- 综合诊断分类 -->
    <h3>综合诊断分类</h3>

    <div
      v-for="d in DIAGNOSIS_TYPES"
      :key="d.value"
      class="line"
    >
      <span>
        <i :style="{ background: d.color }"></i>
        {{ d.label }}
      </span>
      <b>{{ stats.status_counts?.[d.value] || 0 }}</b>
    </div>

    <!-- 24小时负荷 -->
    <h3>24小时负荷（{{ scope }}）</h3>

    <svg
      v-if="hourly.length"
      viewBox="0 0 280 150"
      width="100%"
    >
      <path
        d="M30 10 V125 H270"
        fill="none"
        stroke="#b4c0ca"
      />
      <text x="30" y="140" font-size="10">00</text>
      <text x="145" y="140" font-size="10">12</text>
      <text x="255" y="140" font-size="10">23</text>
      <text x="32" y="10" font-size="10">
        {{ formatNumber(max, 0) }} kWh
      </text>

      <polyline
        v-for="s in series"
        :key="s[0]"
        :points="points(s[0])"
        :stroke="s[1]"
        stroke-width="2"
        fill="none"
      />
    </svg>

    <div class="line">
      <small>绿：居住地 蓝：工作地 橙：公共需求</small>
    </div>

    <!-- 行政区公共需求 -->
    <h3>行政区公共需求（筛选范围）</h3>

    <div
      v-for="d in districts"
      :key="d.district_id"
      class="line"
    >
      <span>{{ d.district_name }}</span>
      <b>{{ formatNumber(d.public_demand, 0) }}</b>
    </div>

    <p class="note">
      单位：kWh/日。工作地为潜在服务，公共需求不等于实际负荷。
    </p>

  </section>
</template>

<style scoped>
.stats {
  padding: 12px;
  font-size: 13px;
}

h3 {
  font-size: 14px;
  color: var(--workspace-text);
}

.cards {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.cards div {
  background: var(--workspace-surface-soft);
  padding: 9px;
  border-radius: 5px;
}

.cards strong {
  display: block;
  font-size: 17px;
  margin-top: 5px;
}

.metric {
  margin: 8px 0;
}

.track {
  height: 7px;
  background: var(--workspace-surface-soft);
  border-radius: 4px;
}

.track i {
  display: block;
  height: 100%;
  border-radius: 4px;
}

.line {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  padding: 5px 0;
}

.line i {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  margin-right: 6px;
}

.note {
  color: var(--workspace-text-soft);
}
</style>