<script setup>
import { computed, ref } from 'vue'
import AnalysisDataTable from './AnalysisDataTable.vue'
import AnalysisHeatMatrix from './AnalysisHeatMatrix.vue'
import AnalysisLineChart from './AnalysisLineChart.vue'

const props = defineProps({
  data: { type: Object, required: true },
  tab: { type: String, required: true },
  metric: { type: String, required: true },
  year: { type: Number, required: true },
  station: Object,
})
const details = ref(false)
const unit = computed(() => props.metric === 'orders' ? '笔' : 'kWh')
const metricLabel = computed(() => props.metric === 'orders' ? '订单量' : '充电量')
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 20 })
const fmt = (value) => value == null ? '—' : format.format(value)
const hourColumns = Array.from({ length: 24 }, (_, hour) => ({ key: hour, label: hour + '时' }))
const daySeries = [
  { label: '工作日', color: '#87AAA3' },
  { label: '周末', color: '#839BB8' },
  { label: '节假日', color: '#C98E78' },
]
const hourly = computed(() => [
  { label: '当前筛选合计', color: '#d8e5e9', dash: '4 5', values: props.data.hourly },
  ...daySeries.filter((s) => props.data.profiles[s.label])
    .map((s) => ({ ...s, values: props.data.profiles[s.label] })),
])
const week = computed(() => props.data.matrix.map((values, i) => ({
  key: i, label: '周' + '一二三四五六日'[i],
  cells: values.map((value) => value == null ? { state: 'missing', label: '缺少统计值' } : { state: 'value', value }),
})))
const durationLabels = ['不足30分钟', '30–60分钟', '1–2小时', '2小时及以上', '时长未知']
const durations = computed(() => props.data.duration.map((value, i) => ({
  label: durationLabels[i],
  value,
  percent: props.data.orders ? value / props.data.orders * 100 : 0,
})))

function monthRange(first, last) {
  if (!first || !last) return []
  const [year, month] = first.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, 1))
  const months = []
  for (let key = first; key <= last; key = date.toISOString().slice(0, 7)) {
    months.push(key)
    date.setUTCMonth(date.getUTCMonth() + 1)
  }
  return months
}
const observed = computed(() => {
  const months = props.data.monthly
  return [
    props.data.period[0]?.slice(0, 7) ?? months[0]?.month,
    props.data.period[1]?.slice(0, 7) ?? months.at(-1)?.month,
  ]
})
const monthlyLabels = computed(() => monthRange(...observed.value))
const monthlySeries = computed(() => {
  const values = new Map(props.data.monthly.map((r) => [r.month, r[props.metric]]))
  return [{
    label: metricLabel.value, color: '#87AAA3',
    values: monthlyLabels.value.map((month) => values.get(month) ?? null),
  }]
})
const regionalColumns = computed(() =>
  (props.year ? monthRange(props.year + '-01', props.year + '-12') : monthlyLabels.value)
    .map((month) => ({ key: month, label: month })),
)
const regionalRows = computed(() => Object.entries(props.data.regional)
  .sort(([left], [right]) => left.localeCompare(right, 'zh-CN'))
  .map(([district, months]) => {
    const records = new Map(months.map((month) => [month.month, month]))
    const [first, last] = observed.value
    return {
      key: district, label: district,
      cells: regionalColumns.value.map(({ key }) => {
        const record = records.get(key)
        if (record && record[props.metric] != null) return { state: 'value', value: record[props.metric] }
        if (!first || key < first || key > last) return { state: 'uncovered', label: '未覆盖' }
        return { state: 'missing', label: record ? '缺少统计值' : '无区月记录' }
      }),
    }
  }))
const detailColumns = [
  { key: 'section', label: '行政区' }, { key: 'month', label: '月份' },
  { key: 'value', label: '统计值' },
]
const detailRows = computed(() => regionalRows.value.flatMap((row) =>
  row.cells.map((cell, i) => ({
    key: row.key + regionalColumns.value[i].key,
    label: row.label, month: regionalColumns.value[i].label,
    value: cell.state === 'value' ? fmt(cell.value) + ' ' + unit.value : cell.label,
  })),
))
</script>

<template>
  <div class="supply-operations-stats" :class="{ 'is-regional-matrix': tab === 'regional' && !details }">
    <template v-if="tab === 'monthly'">
      <p v-if="!data.monthly.length" class="analysis-empty">当前筛选范围无月度记录。</p>
      <template v-else>
        <h3>月度{{ metricLabel }} <small>单位：{{ unit }}</small></h3>
        <AnalysisLineChart title="月度趋势" :labels="monthlyLabels" :series="monthlySeries" :unit="unit" />
      </template>
      <p v-if="station && data.period.length" class="analysis-note">
        运营连续性 · {{ data.period.join(' 至 ') }} · 所选日期类型 {{ data.days }} 天（日均分母），
        有订单 {{ data.active }} 天，未观测到订单 {{ data.days - data.active }} 天。
      </p>
    </template>

    <div v-else-if="tab === 'hourly'" class="operations-hourly">
      <section>
        <h3>小时订单量 <small>单位：笔</small></h3>
        <div class="chart-legend">
          <span v-for="s in hourly" :key="s.label"><i :style="{ background: s.color }"></i>{{ s.label }}</span>
        </div>
        <AnalysisLineChart title="小时订单变化" :labels="hourColumns.map((h) => h.label)" :series="hourly" unit="笔" />
      </section>
      <section>
        <h3>周内订单时段</h3>
        <AnalysisHeatMatrix title="周内订单时段" :columns="hourColumns" :rows="week" unit="笔" />
      </section>
    </div>

    <section v-else-if="tab === 'duration'" class="operations-duration">
      <div v-for="row in durations" :key="row.label" class="duration-row">
        <span>{{ row.label }}</span>
        <span class="analysis-bar" aria-hidden="true"><i :style="{ width: row.percent + '%' }"></i></span>
        <strong>{{ fmt(row.value) }} 笔</strong><span>{{ row.percent.toFixed(1) }}%</span>
      </div>
    </section>

    <template v-else>
      <p v-if="station" class="analysis-empty">清除站点选择后可查看行政区月度对比。</p>
      <p v-else-if="!regionalRows.length" class="analysis-empty">当前筛选范围无行政区月度记录。</p>
      <template v-else>
        <div class="statistics-heading">
          <span>{{ metricLabel }} · {{ unit }}</span>
          <button type="button" :aria-pressed="details" @click="details = !details">{{ details ? '返回矩阵' : '查看完整明细' }}</button>
        </div>
        <AnalysisDataTable v-if="details" label="行政区月度统计明细" :columns="detailColumns" :rows="detailRows" />
        <AnalysisHeatMatrix v-else title="行政区月度对比" :columns="regionalColumns" :rows="regionalRows" :unit="unit" />
      </template>
    </template>
  </div>
</template>
