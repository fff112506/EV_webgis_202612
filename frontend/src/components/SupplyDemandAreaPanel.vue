<script setup>
import { computed } from 'vue'

const props = defineProps({
  name: String, stats: Object, selectedId: Number, areas: Array,
  busy: Boolean, error: String, coverage: Number, gridSize: Number,
  scope: String, taskScope: String,
})
defineEmits(['select', 'retry'])
const formatter = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 1})
const format = value => Number.isFinite(value) ? formatter.format(value) : '—'
const percent = value => Number.isFinite(value) ? `${format(value)}%` : '数据不足'
const measures = computed(() => {
  const row = props.stats
  if (!row) return []
  return [
    ['已知公共充电需求', `${format(row.demand)} 次/天`],
    ['已分配服务量', `${format(row.supply)} 次/天`],
    ['已确认未满足需求', `${format(row.unmet_demand)} 次/天`],
    ['有效需求满足率', percent(row.ratio === null ? null : 100 * row.ratio)],
    ['有效评价面积占比', percent(row.evaluation_coverage === null ? null : 100 * row.evaluation_coverage)],
    ['重点优化面积', `${format(row.priority_area_m2 / 1e6)} km²`],
    ['覆盖盲区缺口', `${format(row.coverage_blind_gap)} 次/天`],
    ['容量缺口', `${format(row.capacity_gap)} 次/天`],
    ['待核查需求', `${format(row.pending_network_demand)} 次/天`],
    ['路网接入不足面积', `${format(row.missing_network_area_m2 / 1e6)} km²`],
    ['片区内候选站', `${format(row.station_count)} 站`],
  ]
})
</script>

<template>
  <section class="area-panel" aria-labelledby="sd-area-current">
    <h2 id="sd-area-current">{{ name ? `${name}供需统计` : '片区供需统计' }}</h2>
    <p>查看范围 {{scope}} · 使用 {{taskScope}} 的既有供需结果</p>
    <p v-if="busy" role="status">正在加载片区统计，地图仍可操作。</p>
    <p v-else-if="error" role="alert">{{ error }} <button type="button" class="retry" @click="$emit('retry')">重试</button></p>
    <p v-else-if="!areas.length">该范围内暂无可统计的片区边界。</p>
    <p v-else-if="!name">从下拉框、地图或下方排行选中片区。再次点击片区内的网格，可查询网格详情。</p>
    <dl v-if="measures.length && !busy">
      <div v-for="[label, value] in measures" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></div>
    </dl>
    <p v-if="stats">按 {{gridSize}} 米格网与片区的陆地相交面积汇总，站点按实际位置统计。待核查需求单列。</p>
  </section>
  <section class="area-panel" aria-labelledby="sd-area-ranking">
    <h2 id="sd-area-ranking">{{scope}}片区缺口排行</h2>
    <p v-if="scope === '武汉全域' && coverage != null">现有片区边界覆盖武汉行政区域约 {{percent(coverage)}}。排行按已确认未满足需求排序。</p>
    <div v-if="areas.length" class="ranking">
      <div class="rank-head"><span>片区</span><span>缺口（次/天）</span></div>
      <button v-for="(area, index) in areas" :key="area.id" type="button" class="rank-row"
              :aria-pressed="area.id === selectedId" @click="$emit('select', area.id)">
        <span><small>{{index + 1}}</small>{{area.name}}</span>
        <strong>{{format(area.unmet_demand)}}</strong>
      </button>
    </div>
  </section>
</template>

<style scoped>
.area-panel { padding: 16px 0; border-bottom: 1px solid var(--workspace-line); }
.area-panel h2 { margin: 0 0 8px; font-size: 16px; font-weight: 700; }
.area-panel p { margin: 8px 0 0; color: var(--workspace-text-soft); font-size: 12px; line-height: 1.65; }
.area-panel dl { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 6px; margin: 0; }
.area-panel dl div { padding: 8px; border: 1px solid var(--workspace-line); border-radius: 5px; background: var(--workspace-surface); }
.area-panel dt { color: var(--workspace-text-soft); font-size: 12px; }
.area-panel dd { margin: 4px 0 0; font-size: 15px; font-weight: 650; font-variant-numeric: tabular-nums; }
.ranking { max-height: 350px; overflow: auto; margin-top: 10px; scrollbar-width: thin; }
.rank-head, .rank-row { display: grid; grid-template-columns: minmax(0,1fr) max-content; gap: 8px; padding: 9px 8px; }
.rank-head { position: sticky; top: 0; background: var(--workspace-surface); color: var(--workspace-text-soft); font-size: 12px; }
.rank-row { width: 100%; text-align: left; background: transparent; color: inherit; border: 0; border-bottom: 1px solid var(--workspace-line); font-size: 14px; }
.rank-row:hover, .rank-row[aria-pressed=true] { background: var(--workspace-accent-soft); }
.rank-row small { display: inline-block; width: 26px; color: var(--workspace-text-soft); }
.rank-row strong { color: var(--workspace-accent); font-variant-numeric: tabular-nums; }
.retry { color: var(--workspace-accent); background: var(--workspace-surface); border: 1px solid var(--workspace-line); border-radius: 4px; padding: 3px 8px; }
</style>
