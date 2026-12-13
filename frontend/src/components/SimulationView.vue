<script setup>
import {computed, onMounted, ref, shallowRef} from 'vue'
import request from '../api/request'
import {getSitingSchemes} from '../api/siting'
import {groupAreas, simulate} from '../areaDemand'

const schemes = ref([]), selected = ref(null), sites = shallowRef([])
const baseline = shallowRef(null), radius = ref(2000), capacity = ref(60)
const busy = ref(true), error = ref(''), improvedOnly = ref(false)
const format = n => n.toLocaleString('zh-CN',{maximumFractionDigits:1})
const valid = computed(() => radius.value >= 100 && radius.value <= 10000 && capacity.value > 0 && capacity.value <= 10000)
const rows = computed(() => valid.value && sites.value.length && baseline.value
  ? simulate(baseline.value.areas, sites.value, radius.value, capacity.value) : [])
const total = computed(() => ['demand','gap','gain','after'].map(key =>
  rows.value.reduce((sum,row) => sum + row[key], 0)))
async function loadSites() {
  busy.value = true
  sites.value = []
  error.value = ''
  try {
    const {data} = await request.get('/api/v1/siting/schemes/' + selected.value, {timeout:30000})
    const points = data.selected_sites.filter(s => s.is_new_site).map(s => [s.longitude, s.latitude])
    if (!points.length || points.some(p => !Array.isArray(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1])))
      throw Error('方案缺少有效的新增站点坐标，请检查方案或切换方案。')
    sites.value = points
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
async function initialize() {
  busy.value = true
  error.value = ''
  baseline.value = null
  try {
    const {data} = await getSitingSchemes()
    schemes.value = data.schemes
    if (!schemes.value.length) throw Error('暂无已保存方案，请先在充电设施选址中保存方案。')
    selected.value = schemes.value[0].scheme_id
    const latest = await request.get('/api/v1/supply-demand/city-jobs/latest')
    const task = latest.data.task_id
    if (!task) throw Error('请先在城市充电供需平衡概览中运行一次全市分析。')
    const city = await request.get('/api/v1/supply-demand/tasks/' + task, {params:{view:'map'}, timeout:60000})
    baseline.value = {...groupAreas(city.data), date:city.data.created_at}
    if (!baseline.value.areas.length) throw Error('全市结果缺少有效缺口，请重新运行全市分析。')
    capacity.value = city.data.capacity_per_station_day || 60
    await loadSites()
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(initialize)
</script>
<template>
  <main class="simulation">
    <h1>武汉市 · 增站前后需求对比</h1>
    <div class="controls" v-if="baseline">
      <label>实施方案<select v-model="selected" @change="loadSites" :disabled="busy">
        <option v-for="s in schemes" :key="s.scheme_id" :value="s.scheme_id">{{s.scheme_name}}</option>
      </select></label>
      <label>直线服务半径（米）<input type="number" v-model.number="radius" min="100" max="10000" step="100"></label>
      <label>单站日容量（次）<input type="number" v-model.number="capacity" min="1" max="10000"></label>
    </div>
    <p v-if="busy" role="status">正在读取方案和全市供需网格…</p>
    <p v-else-if="error" role="alert">{{error}} <button @click="initialize">重新加载</button></p>
    <p v-else-if="!valid">请输入 100 至 10000 米的半径和大于 0 且不超过 10000 次的单站日容量。</p>
    <template v-else-if="rows.length">
      <p>全市基准 {{baseline.date}} · 新增 {{sites.length}} 站 · 仅统计可评估网格，排除 {{baseline.excluded}} 个数据不足的陆地网格。</p>
      <section>
        <article v-for="(name,i) in ['公共需求','实施前缺口','新增满足量','实施后缺口']" :key="name">
          {{name}}<strong>{{format(total[i])}}</strong> 次/天
        </article>
      </section>
      <p>假设总需求和原有站点服务量不变。按新站与网格中心的直线距离从近到远分配剩余需求，受单站容量限制。此估算未重新计算路网通行时间。</p>
      <h2>片区变化 · 约 3 km 见方 <label><input type="checkbox" v-model="improvedOnly"> 仅看有改善的片区</label></h2>
      <table>
        <thead><tr><th>片区编号</th><th>需求（次/天）</th><th>实施前缺口</th><th>新增满足量</th><th>实施后缺口</th><th>缺口减少比例</th></tr></thead>
        <tbody><tr v-for="r in rows.filter(r => !improvedOnly || r.gain>0)" :key="r.id">
          <td>{{r.id}}</td><td>{{format(r.demand)}}</td><td>{{format(r.gap)}}</td><td>{{format(r.gain)}}</td><td>{{format(r.after)}}</td>
          <td><progress :value="r.gain" :max="r.gap || 1"></progress> {{r.gap ? format(100*r.gain/r.gap)+'%' : '—'}}</td>
        </tr></tbody>
      </table>
      <p v-if="improvedOnly && !total[2]">当前参数下没有片区的缺口减少。</p>
    </template>
  </main>
</template>
<style scoped>
.simulation{height:100dvh;overflow:auto;padding:24px 5%;box-sizing:border-box;color:var(--workspace-text);font-size:14px}
h1{font-size:22px}h2{font-size:17px;margin-top:28px}
p,label{color:var(--workspace-text-soft);line-height:1.8;font-size:14px;font-weight:400}
.controls,section,h2{display:flex;gap:16px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.controls,article{background:var(--workspace-surface);border:1px solid var(--workspace-line);padding:16px;border-radius:8px}
select,input[type=number],button{display:block;background:var(--workspace-bg);padding:8px;color:inherit;border:1px solid var(--workspace-line);border-radius:4px;max-width:360px}
article{flex:1}strong{display:block;color:var(--workspace-accent);font-size:26px;margin:8px 0}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums}
td,th{padding:11px;border-bottom:1px solid var(--workspace-line)}
th{position:sticky;top:-24px;background:var(--workspace-surface)}
td:first-child,th:first-child{text-align:left}
progress{width:45%;accent-color:var(--workspace-accent)}
</style>
