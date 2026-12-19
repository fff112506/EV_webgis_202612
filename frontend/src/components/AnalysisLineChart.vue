<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  labels: { type: Array, required: true },
  series: { type: Array, required: true },
  unit: { type: String, required: true },
  maximum: Number,
  precision: { type: Number, default: 20 },
  selectedIndex: Number,
  peakIndex: Number,
})
const emit = defineEmits(['pick'])
const active = ref(null)
const svg = ref(null)
const size = ref({ width: 900, height: 150 })
const left = 56
const top = 10
const right = computed(() => Math.max(120, size.value.width - 27))
const bottom = computed(() => Math.max(45, size.value.height - 23))
let observer
onMounted(() => {
  observer = new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect
    if (width && height) size.value = { width, height }
  })
  observer.observe(svg.value)
})
onBeforeUnmount(() => observer?.disconnect())
const format = computed(() => new Intl.NumberFormat('zh-CN', { maximumFractionDigits: props.precision }))
const percent = computed(() => props.unit === '%')
const fmt = (value, withUnit = false) => format.value.format(value) + (percent.value ? '%' : withUnit ? ' ' + props.unit : '')
const peak = computed(() => {
  if (props.maximum != null) return props.maximum
  const value = Math.max(0, ...props.series.flatMap((s) => s.values.filter(Number.isFinite)))
  if (value <= 4) return Math.max(4, value)
  const power = 10 ** Math.floor(Math.log10(value / 4))
  return 4 * Math.ceil(value / (4 * power)) * power
})
const dx = computed(() => (right.value - left) / Math.max(1, props.labels.length - 1))
const x = (i) => props.labels.length === 1 ? (left + right.value) / 2 : left + dx.value * i
const y = (value) => bottom.value - (value / peak.value) * (bottom.value - top)
const ticks = computed(() => {
  const intervals = Math.max(2, Math.min(12, Math.floor((right.value - left) / 66)))
  const step = Math.max(1, Math.ceil((props.labels.length - 1) / intervals))
  return props.labels.map((label, i) => ({ label, i }))
    .filter(({ i }) => i % step === 0 || i === props.labels.length - 1)
    .filter(({ i }) => i === props.labels.length - 1 || props.labels.length - 1 - i >= step / 2)
})
const lines = computed(() => props.series.map((s) => ({
  ...s,
  path: s.values.map((value, i) => Number.isFinite(value)
    ? (Number.isFinite(s.values[i - 1]) ? 'L' : 'M') + x(i) + ' ' + y(value)
    : '').join(' '),
})))
function pick(index) {
  if (props.selectedIndex != null) emit('pick', index)
}
</script>

<template>
  <div class="analysis-line-chart" @pointerleave="active = null">
    <svg ref="svg" :viewBox="`0 0 ${size.width} ${size.height}`" role="group" :aria-label="title + '，单位 ' + unit">
      <g v-for="n in [0, 1, 2, 3, 4]" :key="n">
        <line :x1="left" :x2="right" :y1="y(peak * n / 4)" :y2="y(peak * n / 4)" class="chart-grid" />
        <text :x="left - 8" :y="y(peak * n / 4) + 4" text-anchor="end">{{ fmt(peak * n / 4) }}</text>
      </g>
      <path :d="`M${left} ${top}V${bottom}H${right}`" class="chart-axis" />
      <text v-for="tick in ticks" :key="tick.i" :x="x(tick.i)" :y="bottom + 17" text-anchor="middle">{{ tick.label }}</text>
      <line v-if="selectedIndex != null" :x1="x(selectedIndex)" :x2="x(selectedIndex)"
            :y1="top" :y2="bottom" class="chart-selected-hour" />
      <g v-for="line in lines" :key="line.label">
        <path :d="line.path" :stroke="line.color" :stroke-dasharray="line.dash" class="chart-line" />
        <template v-for="(value, index) in line.values" :key="index">
          <circle v-if="Number.isFinite(value) && (labels.length <= 24 || active === index || selectedIndex === index)"
                  :cx="x(index)" :cy="y(value)" :r="peakIndex === index ? 5 : active === index || selectedIndex === index ? 4 : 2.5"
                  :fill="selectedIndex === index || peakIndex === index ? '#D7C59C' : line.color" />
        </template>
      </g>
      <line v-if="active != null" :x1="x(active)" :x2="x(active)" :y1="top" :y2="bottom" class="chart-guide" />
      <rect v-for="(label, index) in labels" :key="label" class="chart-hit" tabindex="0"
            :x="Math.max(left - 6, x(index) - dx / 2)" :y="top"
            :width="Math.min(right + 6, x(index) + dx / 2) - Math.max(left - 6, x(index) - dx / 2)"
            :height="bottom - top"
            :aria-label="[label, ...series.map((s) => s.label + ' ' + (s.values[index] == null ? '暂无数据' : fmt(s.values[index], true)))].join('，')"
            @pointerenter="active = index" @focus="active = index" @blur="active = null" @keydown.esc="active = null"
            @click="pick(index)" @keydown.enter="pick(index)" />
    </svg>
    <div v-if="active != null && labels[active]" class="chart-tooltip" role="status"
         :style="{ left: `clamp(88px, ${100 * x(active) / size.width}%, calc(100% - 88px))` }">
      <strong>{{ labels[active] }}</strong>
      <span v-for="s in series" :key="s.label">
        <i :style="{ background: s.color }"></i>{{ s.label }}
        <b>{{ s.values[active] == null ? '暂无数据' : fmt(s.values[active], true) }}</b>
      </span>
    </div>
  </div>
</template>
