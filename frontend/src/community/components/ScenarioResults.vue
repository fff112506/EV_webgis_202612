<script setup>
import { computed } from 'vue'
import AnalysisLineChart from '../../components/AnalysisLineChart.vue'
import AnalysisRankList from '../../components/AnalysisRankList.vue'
import '../../components/gis-workbench.css'
import { classifyMetric, configs, legendEntries, validMetric } from '../community-map-style.js'

const props = defineProps({stage: String, layer: String, activeClass: [String, Number], summary: Object, rows: Array,
  selected: Object, district: String, scope: String, hourly: Array, hour: Number, busy: Boolean, error: String})
defineEmits(['back', 'highlight', 'rank', 'hour'])

const metrics = {
  demand: [['valid_count','有效分析小区','个'], ['estimated_nev','新能源汽车估算数量','辆'],
    ['total_demand','日均总充电需求','kWh/日'], ['home_demand','居住地意向需求','kWh/日']],
  supply: [['private_chargers','私人充电桩估算数量','个'], ['effective_capacity','居住地有效容量','kWh/日'],
    ['home_supply','居住地测算服务量','kWh/日'], ['work_served','工作地潜在服务量','kWh/日']],
  diagnosis: [['home_satisfaction','居住地需求满足率','%'], ['public_dependency','公共充电依赖度','%'],
    ['home_gap','居住地充电缺口','kWh/日'], ['public_demand','公共充电需求','kWh/日']],
}
const diagnosisDetails = [['external_demand','外部充电需求','kWh/日'],
  ['allocated_public_demand','已空间分配公共需求','kWh/日'], ['unallocated_public_demand','未空间分配公共需求','kWh/日']]
const detailGroups = [
  ['小区基础信息', [['district_name','行政区'], ['estimated_households','估算户数','户'], ['estimated_parking','估算停车位','个']]],
  ['需求测算', metrics.demand.slice(1)],
  ['供给测算', [...metrics.supply, ['work_intended_demand','工作地意向需求','kWh/日']]],
  ['平衡诊断', [...metrics.diagnosis, ...diagnosisDetails]],
]
const decimal = new Intl.NumberFormat('zh-CN',{maximumFractionDigits: 1})
const number = value => validMetric(value) ? decimal.format(Number(value)) : '暂无数据'
function display(value, unit) {
  if (!unit) return [value || '暂无数据', '']
  if (!validMetric(value)) return ['暂无数据', '']
  const numeric = Number(value)
  if (unit === '%') return [`${number(numeric * 100)}%`, '']
  if (unit === 'kWh/日' && numeric >= 10000) return [number(numeric / 1000), 'MWh/日']
  if ((unit === '辆' || unit === '个') && numeric >= 10000) return [number(numeric / 10000), `万${unit}`]
  return [number(numeric), unit]
}
const displayText = (value,unit) => display(value,unit).filter(Boolean).join(' ')
const kpis = computed(() => metrics[props.stage].map(([key,label,unit]) => ({key,label,pair:display(props.summary[key],unit)})))
const diagnosis = computed(() => configs.scenario_diagnosis.categories[props.selected?.comprehensive_diagnosis_type]?.[0] || '无法评估')
const distributionLayer = computed(() => props.stage === 'diagnosis' ? 'scenario_diagnosis' : props.layer)
const distribution = computed(() => {
  const config = configs[distributionLayer.value]
  const counts = new Map()
  for (const row of props.rows) {
    const key = classifyMetric(config, row[config.field || distributionLayer.value])
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  return legendEntries(config).map(entry => {
    const count = counts.get(entry.key) || 0
    return {...entry, count, percent: props.rows.length ? 100 * count / props.rows.length : 0}
  })
})

const homeShare = computed(() => {
  const {total_demand: total, home_demand: home} = props.summary
  return validMetric(home) && validMetric(total) && total > 0 && home >= 0 && home <= total ? home / total : null
})
const otherDemand = computed(() => homeShare.value == null ? null : props.summary.total_demand - props.summary.home_demand)
const barGroups = [
  {title:'居住地充电供给', fields:[['home_demand','意向需求','#839bb8'],['effective_capacity','有效容量','#69b4c3'],['home_supply','测算服务量','#80c7ac']]},
  {title:'工作地充电补充', fields:[['work_intended_demand','意向需求','#839bb8'],['work_served','潜在服务量','#80c7ac']]},
]
const supplyGroups = computed(() => barGroups.map(group => {
  const max = Math.max(1, ...group.fields.map(([key]) => Number(props.summary[key]) || 0))
  return {...group, bars: group.fields.map(([key,label,color]) => ({label,color,
    text: displayText(props.summary[key], 'kWh/日'), width: validMetric(props.summary[key]) ? 100 * props.summary[key] / max : null}))}
}))
const workShare = computed(() => {
  const {work_intended_demand: demand, work_served: served} = props.summary
  return validMetric(served) && validMetric(demand) && demand > 0 ? served / demand : null
})
const ranking = computed(() => {
  const groups = new Map()
  for (const row of props.rows) {
    if (!validMetric(row.total_demand)) continue
    const city = props.district === 'all'
    const key = city ? row.district_id : row.community_id
    if (key == null) continue
    const label = city ? row.district_name : row.community_name
    if (!groups.has(key)) groups.set(key,{key:String(key),label:label || String(key),value:0})
    groups.get(key).value += Number(row.total_demand)
  }
  const sorted = [...groups.values()].sort((a,b) => b.value-a.value).slice(0,8)
  const maximum = sorted[0]?.value || 1
  return sorted.map(item => ({...item,display:displayText(item.value,'kWh/日'),percent:100*item.value/maximum}))
})

const curve = computed(() => {
  const values = Array(24).fill(null)
  for (const row of props.hourly || []) {
    if (row.hour >= 0 && row.hour <= 23 && validMetric(row.hourly_total_demand)) values[row.hour] = Number(row.hourly_total_demand)
  }
  const max = Math.max(...values.filter(Number.isFinite))
  const divisor = max >= 10000 ? 1000 : 1
  return {unit:divisor === 1 ? 'kWh' : 'MWh', max, peak:Number.isFinite(max) && max > 0 ? values.indexOf(max) : null,
    hasValues:Number.isFinite(max), series:[{label:'模型估算充电负荷',color:'#80c7ba',values:values.map(v => v == null ? null : v/divisor)}]}
})
const hours = Array.from({length:24},(_,i) => `${String(i).padStart(2,'0')}:00`)
</script>

<template>
  <aside class="scenario-results" aria-label="小区分析结果">
    <header class="result-head">
      <div><h2>{{selected ? selected.community_name || '小区详情' : '当前范围统计'}}</h2><p>{{selected ? diagnosis : scope}}</p></div>
      <button v-if="selected" type="button" class="secondary" @click="$emit('back')">返回范围统计</button>
    </header>
    <div class="result-scroll">
      <p v-if="error" class="feedback" role="alert">{{error}}</p>
      <p v-else-if="busy" class="feedback" role="status">正在加载分析结果…</p>

      <template v-if="selected">
        <section v-for="[title,fields] in detailGroups" :key="title" class="result-card">
          <h3>{{title}}</h3><dl class="detail-list">
            <template v-for="[key,label,unit] in fields" :key="key">
              <dt>{{label}}</dt><dd>{{displayText(selected[key],unit)}}</dd>
            </template>
          </dl>
        </section>
      </template>
      <template v-else-if="rows.length">
        <div class="result-kpis">
          <article v-for="item in kpis" :key="item.key" :class="{attention:stage==='diagnosis' && ['public_dependency','home_gap'].includes(item.key)}">
            <h3>{{item.label}}</h3><strong>{{item.pair[0]}}</strong><small v-if="item.pair[1]"> {{item.pair[1]}}</small>
          </article>
        </div>
        <section v-if="stage==='demand'" class="result-card">
          <h3>充电需求构成</h3>
          <div v-if="homeShare != null" class="composition">
            <div class="donut" :style="{'--share': homeShare * 100 + '%'}"><strong>{{number(homeShare*100)}}%</strong></div>
            <dl><div><dt><i></i>居住地意向</dt><dd>{{displayText(summary.home_demand,'kWh/日')}}</dd></div>
              <div><dt><i></i>其他充电意向</dt><dd>{{displayText(otherDemand,'kWh/日')}}</dd></div></dl>
          </div>
          <p v-else>暂无可用的需求构成数据。</p>
        </section>
        <section v-for="group in stage==='supply' ? supplyGroups : []" :key="group.title" class="result-card">
          <h3>{{group.title}}</h3>
          <div v-for="bar in group.bars" :key="bar.label" class="compare-bar">
            <div><span>{{bar.label}}</span><strong>{{bar.text}}</strong></div>
            <div v-if="bar.width != null" class="track"><i :style="{width:bar.width+'%',background:bar.color}"></i></div>
          </div>
          <p v-if="group.title==='工作地充电补充'">潜在服务占工作地意向需求 {{displayText(workShare,'%')}}。</p>
          <p v-else>有效容量为模型估算的服务上限，测算服务量为模型分配到居住地的需求量。</p>
        </section>
        <section class="result-card">
          <h3>{{stage==='diagnosis' ? '综合供需诊断类型分布' : `${configs[distributionLayer].label}等级分布`}}</h3>
          <p>按当前范围内小区计数，点击分类可高亮地图。</p>
          <button v-for="item in distribution" :key="item.key" type="button" class="distribution-row"
                  :disabled="!item.count" :aria-pressed="item.key===activeClass"
                  @click="$emit('highlight',distributionLayer,item.key)">
            <span><i :style="{background:item.color}"></i>{{item.label}}</span>
            <strong>{{number(item.count)}} 个 · {{number(item.percent)}}%</strong>
            <span class="track"><i :style="{width:item.percent+'%',background:item.color}"></i></span>
          </button>
        </section>
        <section v-if="stage==='demand' && ranking.length" class="result-card">
          <h3>{{district==='all' ? '行政区充电需求排名' : '区内小区充电需求排名'}}</h3>
          <AnalysisRankList :items="ranking" @select="$emit('rank',$event)" />
        </section>
        <details v-if="stage==='diagnosis'" class="result-card">
          <summary>详细诊断指标</summary>
          <dl class="detail-list"><template v-for="[key,label,unit] in diagnosisDetails" :key="key"><dt>{{label}}</dt><dd>{{displayText(summary[key],unit)}}</dd></template></dl>
        </details>
      </template>
      <p v-else-if="!busy && !error" class="feedback">当前范围暂无分析结果。</p>
      <section v-if="stage==='diagnosis' && (rows.length || selected)" class="result-card">
        <h3>时序负荷分析</h3>
        <p>模型估算充电负荷 · 单位 {{curve.unit}}<template v-if="curve.peak != null"> · 峰值 {{hours[curve.peak]}}，{{number(curve.max / (curve.unit==='MWh' ? 1000 : 1))}} {{curve.unit}}</template></p>
        <AnalysisLineChart v-if="curve.hasValues" title="模型估算充电负荷" :labels="hours" :series="curve.series" :unit="curve.unit"
          :precision="1" :selected-index="hour" :peak-index="curve.peak" @pick="$emit('hour',$event)" />
        <p v-else>暂无可用的时序结果。</p>
      </section>
      <p class="feedback methodology">本页为模型估算。工作地潜在服务量与空间分配的公共需求用于规划分析，实际运营情况需另行核验。</p>
    </div>
  </aside>
</template>

<style scoped>
.scenario-results { display:flex; flex-direction:column; min-height:0; min-width:0; }
.result-head { display:flex; flex:none; align-items:center; justify-content:space-between; gap:8px; padding:11px 12px; border-bottom:1px solid var(--workspace-line); }
.result-head h2 { margin:0; font-size:17px; overflow-wrap:anywhere; }
.result-head p { margin:3px 0 0; }
.result-scroll { overflow:auto; min-height:0; flex:1; padding:10px; scrollbar-width:thin; }
.result-kpis { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; margin-bottom:8px; }
.result-kpis article,.result-card { padding:9px 10px; border:1px solid var(--workspace-line); border-radius:6px; background:var(--workspace-bg-raised); }
.result-kpis article { min-height:71px; }
.result-kpis h3,.result-card h3,.result-card summary { margin:0 0 6px; font-size:14px; font-weight:650; }
.result-kpis h3 { font-size:12px; color:var(--workspace-text-soft); }
.result-kpis strong { font-size:clamp(16px,1.4vw,24px); color:#7ed9cf; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
.result-kpis .attention strong { color:#ecc498; }
.result-kpis small,p { color:var(--workspace-text-soft); font-size:12px; line-height:1.5; }
.result-kpis small { margin-inline-start:4px; }
.result-card { margin-bottom:8px; }
.result-card p { margin:4px 0 7px; }
.result-card summary { cursor:pointer; margin-bottom:0; }
.secondary,.distribution-row { color:inherit; font:inherit; cursor:pointer; }
.secondary { padding:5px 7px; white-space:nowrap; border:1px solid var(--workspace-line); border-radius:4px; background:var(--workspace-surface); }
.distribution-row,.compare-bar { width:100%; margin-top:4px; padding:4px; font-size:12px; }
.distribution-row { display:grid; grid-template-columns:minmax(0,1fr) max-content; gap:4px 6px; border:1px solid transparent; border-radius:4px; text-align:left; background:transparent; }
.distribution-row:hover:not(:disabled),.distribution-row[aria-pressed=true] { border-color:var(--workspace-line-strong); background:var(--workspace-accent-soft); }
.distribution-row:disabled { opacity:.6; cursor:default; }
.distribution-row>span:first-child i,.composition dt i { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px; }
.track { display:block; grid-column:1/-1; height:5px; overflow:hidden; border-radius:4px; background:#2b4552; }
.track i { display:block; height:100%; border-radius:inherit; }
.compare-bar>div:first-child,.composition dl>div { display:flex; align-items:baseline; justify-content:space-between; gap:6px; margin-bottom:4px; }
.composition { display:grid; grid-template-columns:76px minmax(0,1fr); align-items:center; gap:10px; }
.composition dl { font-size:12px; }
.composition dd,.detail-list dd { margin:0; text-align:right; }
.composition dt i { background:#75cbbb; }
.composition dl>div:last-child i { background:#8fa9c3; }
.donut { aspect-ratio:1; display:grid; place-items:center; border-radius:50%; background:conic-gradient(#75cbbb 0 var(--share),#8fa9c3 var(--share) 100%); }
.donut strong { display:grid; place-items:center; width:72%; aspect-ratio:1; background:var(--workspace-bg-raised); border-radius:50%; font-size:13px; }
.detail-list { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:7px; margin:8px 0 2px; font-size:13px; }
.detail-list dt { color:var(--workspace-text-soft); }
.feedback { margin:0 0 8px; }
.feedback[role=alert] { color:var(--workspace-red); }
.methodology { margin-top:10px; }
</style>
