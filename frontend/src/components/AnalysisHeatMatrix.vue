<script setup>
import { computed } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  columns: { type: Array, required: true },
  rows: { type: Array, required: true },
  unit: { type: String, required: true },
})
const ramp = ['#334B60', '#547D89', '#87AAA3', '#D7C59C', '#C98E78']
const fmt = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 20 })
const max = computed(() => props.rows.reduce((current, row) =>
  row.cells.reduce((highest, cell) => Math.max(highest, cell.value ?? 0), current), 0))
const hasUnknowns = computed(() => props.rows.some((r) => r.cells.some((c) => c.state !== 'value')))
const hasUncovered = computed(() => props.rows.some((r) => r.cells.some((c) => c.state === 'uncovered')))

function tint(value) {
  if (value === 0) return '#273e54'
  const position = (Math.max(0, value) / (max.value || 1)) * (ramp.length - 1)
  const start = Math.min(Math.floor(position), ramp.length - 2)
  return `color-mix(in srgb, ${ramp[start]} ${100 * (1 - position + start)}%, ${ramp[start + 1]})`
}
function describe(row, index, cell) {
  return [row.label, props.columns[index].label,
    cell.state === 'value' ? fmt.format(cell.value) + ' ' + props.unit : cell.label].join(' · ')
}
</script>

<template>
  <div class="analysis-matrix">
    <div class="matrix-legend" :aria-label="'颜色图例，单位 ' + unit">
      <span><i class="matrix-zero"></i>0 {{ unit }}</span>
      <span v-if="max > 0">低 <i class="matrix-ramp" :style="{ background: 'linear-gradient(90deg,' + ramp.join(',') + ')' }"></i> {{ fmt.format(max) }} {{ unit }}</span>
      <span v-if="hasUnknowns"><i class="matrix-cell--missing"></i>无记录或缺失</span>
      <span v-if="hasUncovered"><i class="matrix-cell--uncovered"></i>未覆盖</span>
    </div>
    <div class="matrix-scroll" tabindex="0" :aria-label="title">
      <table :aria-label="title">
        <thead><tr><th scope="col"></th><th v-for="column in columns" :key="column.key" scope="col">{{ column.label }}</th></tr></thead>
        <tbody>
          <tr v-for="row in rows" :key="row.key">
            <th scope="row">{{ row.label }}</th>
            <td v-for="(cell, i) in row.cells" :key="columns[i].key"
                :class="'matrix-cell--' + cell.state" :title="describe(row, i, cell)"
                :aria-label="describe(row, i, cell)"
                :style="cell.state === 'value' ? { background: tint(cell.value) } : null"></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
