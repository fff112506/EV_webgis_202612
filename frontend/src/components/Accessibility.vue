<script setup>
import {
  ref,
  shallowRef,
  computed,
  onMounted,
  onBeforeUnmount,
  watch,
  nextTick,
} from 'vue'
import OlMap from 'ol/Map.js'
import View from 'ol/View.js'
import Feature from 'ol/Feature.js'
import Point from 'ol/geom/Point.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Style, Circle, Stroke, Fill } from 'ol/style.js'
import { fromLonLat } from 'ol/proj.js'
import { createTiandituLayers } from '../tianditu'
import { createWuhanBoundaryLayer } from '../wuhan-boundary'
import req from '../api/request'
import AnalysisModuleToolbar from './AnalysisModuleToolbar.vue'
import AnalysisFloatPanel from './AnalysisFloatPanel.vue'
import AnalysisBottomPanel from './AnalysisBottomPanel.vue'
import AnalysisRankList from './AnalysisRankList.vue'
import AnalysisDataTable from './AnalysisDataTable.vue'
import AnalysisLineChart from './AnalysisLineChart.vue'
import AnalysisModeNav from './AnalysisModeNav.vue'
import { analysisTitles } from '../analysis-navigation.js'
import './gis-workbench.css'
import './accessibility-workbench.css'

defineProps({ embedded: Boolean })

const target = ref(),
  workspace = ref(),
  area = ref(''),
  scope = ref('all'),
  district = ref(''),
  method = ref('straight'),
  threshold = ref(1000),
  picked = ref([]),
  info = ref(''),
  stage = ref(''),
  busy = ref(false),
  day = ref(0),
  hour = ref(8),
  playing = ref(false),
  focus = ref(null)
const sites = shallowRef([]),
  regions = shallowRef([]),
  result = shallowRef(null),
  layers = ref([true, true, true, true]),
  submitted = shallowRef(null)
const timeOpen = ref(true)
const tableOpen = ref(false)
const timeHeight = ref()
const tableHeight = ref(34)
const loadingFacilities = ref(false)
const labels = [
  { name: '设施点位', color: '#537BA5' },
  { name: '服务范围', color: '#87AAA3' },
  { name: '已覆盖需求', color: '#71AFA0' },
  { name: '未覆盖需求', color: '#C98E78' },
]
const names = { straight: '直线距离', distance: '路网距离', time: '路网时间' }
const dayOptions = [{ id: '0', label: '工作日' }, { id: '1', label: '周末' }]
const hours = Array.from({ length: 24 }, (_, index) => String(index).padStart(2, '0') + ':00')
const columns = [
  { key: 'region', label: '行政区' },
  { key: 'area', label: '区域面积（km²）' },
  { key: 'served', label: '覆盖面积（km²）' },
  { key: 'space', label: '空间覆盖率' },
  { key: 'count', label: '已覆盖 / 有效需求点' },
  { key: 'demand', label: '需求点覆盖率' },
  { key: 'weighted', label: '加权覆盖率' },
]
const rateFields = ['space', 'demand', 'weighted']
const fmt = (v) =>
  v == null ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const pct = (a, b) => (a != null && b ? fmt((100 * a) / b) + '%' : '—')
const barPercent = (value) => Number.isFinite(value) ? Math.min(100, Math.max(0, value * 100)) : 0
const selected = computed(() =>
  result.value?.regions.find((r) => r.id === focus.value),
)
const evaluated = computed(
  () => selected.value?.evaluation || result.value?.evaluation,
)
const curve = computed(() => evaluated.value?.curves?.[day.value])
const series = computed(() => [{
  label: '加权需求覆盖率', color: '#87AAA3',
  values: (curve.value || []).map((value) => value == null ? null : 100 * value),
}])
const ranking = computed(() =>
  [...(result.value?.regions || [])].sort(
    (a, b) => b.served / b.area - a.served / a.area,
  ),
)
const displayed = computed(() =>
  selected.value ? [selected.value] : ranking.value,
)
const served = computed(() => displayed.value.reduce((s, r) => s + r.served, 0))
const totalArea = computed(() =>
  displayed.value.reduce((s, r) => s + r.area, 0),
)
function weighted(evaluation) {
  return evaluation?.curves ? evaluation.curves[day.value]?.[hour.value] : evaluation?.static
}
const coverage = computed(() => [
  { key: 'space', label: '空间覆盖率', value: pct(served.value, totalArea.value), description: '服务覆盖面积占评价区域面积的比例。' },
  { key: 'demand', label: '需求点覆盖率', value: pct(evaluated.value?.covered, evaluated.value?.total), description: '已覆盖需求点占有效需求点的比例。' },
  { key: 'weighted', label: '加权需求覆盖率', value: pct(weighted(evaluated.value), 1), description: '已覆盖需求点的需求权重占全部有效需求权重的比例。' },
])
const rankItems = computed(() => ranking.value.map((row) => ({
  key: row.id, label: row.name, display: pct(row.served, row.area),
  percent: barPercent(row.served / row.area),
})))
const coverageRows = computed(() => ranking.value.map((row) => ({
  key: row.id, label: row.name, area: fmt(row.area), served: fmt(row.served),
  space: row.served != null && row.area ? row.served / row.area : null,
  count: fmt(row.evaluation?.covered) + ' / ' + fmt(row.evaluation?.total),
  demand: row.evaluation?.covered != null && row.evaluation.total ? row.evaluation.covered / row.evaluation.total : null,
  weighted: weighted(row.evaluation),
})))
const evaluatedName = computed(() => {
  const id = submitted.value?.area
  return selected.value?.name || regions.value.find((region) => region.get('id') === id)?.get('name') || '武汉市全域'
})
const geo = new GeoJSON(),
  sources = labels.map(() => new VectorSource())
const circle = (color, r, outline = 'white', width = 0.85) =>
  new Style({
    image: new Circle({
      radius: r,
      fill: new Fill({ color }),
      stroke: new Stroke({ color: outline, width }),
    }),
  })
const styles = [
  circle(labels[0].color, 4.5),
  new Style({
    fill: new Fill({ color: labels[1].color + '55' }),
    stroke: new Stroke({ color: '#527e77', width: 1.3 }),
  }),
  circle(labels[2].color, 2.8, '#eff8f3', 0.7),
  circle(labels[3].color, 3.4, '#fff6ef', 0.85),
]
const highlighted = circle('#537BA5', 6.5, '#efcf95', 2.2)
const districtSource = new VectorSource()
const overlays = sources.map(
  (source, i) =>
    new VectorLayer({
      source,
      style:
        i === 0
          ? (f) =>
              picked.value.includes(f.get('id')) ? highlighted : styles[0]
          : styles[i],
    }),
)
let map,
  job,
  poll,
  timer,
  sequence = 0
const lifetime = new AbortController()
function stop() {
  clearInterval(timer)
  playing.value = false
}
function play() {
  if (playing.value) return stop()
  playing.value = true
  timer = setInterval(() => (hour.value = (hour.value + 1) % 24), 1200)
}
function chooseHour(index) {
  stop()
  hour.value = index
}
function fit(ext) {
  const node = workspace.value
  const size = map?.getSize()
  if (!node || !size?.every((n) => n > 0) || !ext || !Number.isFinite(ext[0])) return
  const side = (selector) => Math.min(size[0] * .34, (node.querySelector(selector)?.offsetWidth || 0) + 28)
  const dock = node.querySelector(tableOpen.value ? '.access-table' : '.access-time')
  const bottom = dock?.offsetHeight ? Math.min(size[1] * .65, size[1] - dock.offsetTop + 14) : 50
  const top = Math.max(76, (node.querySelector('.access-layers')?.offsetHeight || 0) + 26)
  map.getView().fit(ext, {
    padding: [top, side('.access-results'), bottom, side('.access-settings')],
    duration: 200, maxZoom: 14,
  })
}
function fitService() {
  const extent = sources[1].getExtent()
  if (Number.isFinite(extent[0])) fit(extent)
  else if (submitted.value?.area) locate(submitted.value.area)
  else fit(sources[0].getExtent())
}
function locate(id) {
  const f = regions.value.find((r) => r.get('id') == id)
  if (f) fit(f.getGeometry().getExtent())
}
watch(area, locate)
watch(method, (v) => (threshold.value = v === 'time' ? 10 : 1000))
watch(layers, () => overlays.forEach((l, i) => l.setVisible(layers.value[i])), {
  deep: true,
})
watch(picked, () => overlays[0].changed())
function point(lng, lat, props) {
  return new Feature({ ...props, geometry: new Point(fromLonLat([lng, lat])) })
}
async function initialize() {
  if (loadingFacilities.value) return
  loadingFacilities.value = true
  if (!busy.value) stage.value = '正在加载设施与区界…'
  try {
    const [s, b] = await Promise.all([
      req.get('/api/v1/coverage/facilities', {
        timeout: 60000,
        signal: lifetime.signal,
      }),
      req.get('/api/community/districts', {
        timeout: 60000,
        signal: lifetime.signal,
      }),
    ])
    if (lifetime.signal.aborted) return
    sites.value = s
    regions.value = geo.readFeatures(b, { featureProjection: 'EPSG:3857' })
    districtSource.clear()
    districtSource.addFeatures(regions.value)
    sources[0].clear()
    sources[0].addFeatures(s.map((r) => point(r.lng, r.lat, r)))
    fit(sources[0].getExtent())
    if (!busy.value) stage.value = ''
  } catch {
    if (!busy.value && !lifetime.signal.aborted) stage.value = '设施或区界加载失败，请重试'
  } finally {
    loadingFacilities.value = false
  }
}
onMounted(() => {
  map = new OlMap({
    target: target.value,
    view: new View({ center: fromLonLat([114.3, 30.58]), zoom: 10 }),
    layers: [
      ...createTiandituLayers(),
      new VectorLayer({ source: districtSource, style: new Style({ stroke: new Stroke({ color: '#5b859c', width: 1 }) }) }),
      createWuhanBoundaryLayer(),
      overlays[1],
      overlays[2],
      overlays[3],
      overlays[0],
    ],
  })
  map.on('singleclick', (e) =>
    map.forEachFeatureAtPixel(e.pixel, (f, l) => {
      if (l !== overlays[0]) return
      const id = f.get('id')
      info.value = f.get('name')
      if (scope.value === 'picked')
        picked.value = picked.value.includes(id)
          ? picked.value.filter((x) => x !== id)
          : [...picked.value, id]
      return true
    }),
  )
  initialize()
})
function render(r) {
  sources.slice(1).forEach((s) => s.clear())
  sources[1].addFeatures(
    geo.readFeatures(r.geometry, { featureProjection: 'EPSG:3857' }),
  )
  for (const flag of [true, false])
    sources[flag ? 2 : 3].addFeatures(
      r.points
        .filter((p) => Boolean(p[4]) === flag)
        .map((p) => point(p[1], p[2], { id: p[0] })),
    )
  nextTick(fitService)
}
async function cancel() {
  sequence++
  clearTimeout(poll)
  busy.value = false
  stage.value = '已取消'
  stop()
  if (job) {
    const id = job
    job = null
    await req.delete('/api/v1/coverage/jobs/' + id).catch(() => {})
  }
}
async function analyze() {
  if (busy.value) return
  if (scope.value === 'picked' && !picked.value.length) {
    stage.value = '请在地图选择设施'
    return
  }
  if (scope.value === 'district' && !district.value) {
    stage.value = '请选择设施所在区'
    return
  }
  if (!(
    threshold.value > 0 &&
    threshold.value <= (method.value === 'time' ? 120 : 100000)
  )) {
    stage.value = '阈值超出范围'
    return
  }
  const seq = ++sequence
  busy.value = true
  stage.value = '正在提交'
  stop()
  try {
    const criteria = {
      area: area.value || null,
      ids: scope.value === 'picked' ? picked.value : null,
      district: scope.value === 'district' ? district.value : null,
      method: method.value,
      threshold: threshold.value,
    }
    const { id } = await req.post('/api/v1/coverage/jobs', criteria)
    if (sequence !== seq) {
      await req.delete('/api/v1/coverage/jobs/' + id)
      return
    }
    job = id
    async function tick() {
      try {
        const r = await req.get('/api/v1/coverage/jobs/' + id, {
          timeout: 30000,
        })
        if (seq !== sequence) return
        stage.value = r.stage
        if (r.status === 'running') {
          poll = setTimeout(tick, 800)
          return
        }
        if (r.status === 'done') {
          result.value = r.result
          submitted.value = criteria
          focus.value = null
          render(r.result)
          stage.value = '分析完成'
        }
        busy.value = false
        job = null
      } catch (e) {
        if (sequence === seq) {
          await cancel()
          stage.value = '任务读取失败，请重试'
        }
      }
    }
    await tick()
  } catch (e) {
    if (seq === sequence) {
      busy.value = false
      stage.value = e.message
    }
  }
}
function reset() {
  cancel()
  result.value = null
  submitted.value = null
  tableOpen.value = false
  focus.value = null
  area.value = ''
  scope.value = 'all'
  district.value = ''
  picked.value = []
  info.value = ''
  method.value = 'straight'
  threshold.value = 1000
  sources.slice(1).forEach((s) => s.clear())
  nextTick(() => fit(sources[0].getExtent()))
  stage.value = ''
}
function inspect(id) {
  focus.value = focus.value === id ? null : id
  if (focus.value != null) locate(id)
  else fitService()
}
onBeforeUnmount(() => {
  cancel()
  lifetime.abort()
  map?.dispose()
})
</script>
<template>
  <section class="access">
    <AnalysisModuleToolbar :title="analysisTitles.coverage" :embedded="embedded" />
    <div ref="workspace" class="gis-workspace access-workspace"
         :class="{ 'has-drawer': tableOpen || (timeOpen && curve) }"
         :style="{ '--drawer-height': tableOpen ? tableHeight + '%' : timeHeight == null ? undefined : timeHeight + '%' }">
      <main class="gis-map">
        <div ref="target" class="access-map" aria-label="武汉市充电设施空间可达性地图"></div>
        <details class="access-layers" open>
          <summary>图层与图例</summary>
          <div class="access-layer-options">
            <label v-for="(layer, i) in labels" :key="layer.name">
              <input type="checkbox" v-model="layers[i]">
              <i :class="{ 'area-symbol': i === 1 }" :style="{ '--layer-color': layer.color }" aria-hidden="true"></i>
              <span>{{ layer.name }}</span>
            </label>
            <button type="button" :disabled="!result" @click="fitService">定位服务范围</button>
          </div>
        </details>
      </main>

      <AnalysisFloatPanel title="分析参数" class="access-settings">
        <form class="access-form" novalidate @submit.prevent="analyze">
          <label>需求评价区域
            <select v-model="area">
              <option value="">武汉市全域</option>
              <option v-for="r in regions" :key="r.get('id')" :value="r.get('id')">{{ r.get('name') }}</option>
            </select>
          </label>
          <label>设施范围
            <select v-model="scope">
              <option value="all">全部设施</option>
              <option value="district">指定区域设施</option>
              <option value="picked">地图选择设施</option>
            </select>
          </label>
          <label v-if="scope === 'district'">设施所在区
            <select v-model="district">
              <option value="">请选择设施所在区</option>
              <option v-for="r in regions" :key="r.get('id')">{{ r.get('name') }}</option>
            </select>
          </label>
          <p v-if="scope === 'picked'" class="access-note">点击地图设施选择或取消，已选择 {{ picked.length }} 个。</p>
          <label>分析方式
            <select v-model="method">
              <option v-for="(name, key) in names" :key="key" :value="key">{{ name }}</option>
            </select>
          </label>
          <label>服务阈值（{{ method === 'time' ? '分钟' : '米' }}）
            <input v-model.number="threshold" type="number" min="1" :max="method === 'time' ? 120 : 100000">
          </label>
          <div class="access-presets" role="group" aria-label="服务阈值快捷选择">
            <button v-for="n in method === 'time' ? [5, 10, 15, 20] : [500, 1000, 2000, 3000]"
                    :key="n" type="button" :aria-pressed="threshold === n" @click="threshold = n">{{ n }}</button>
          </div>
          <div class="access-actions">
            <button type="submit" class="access-primary" :disabled="busy">开始分析</button>
            <button type="button" :disabled="!busy" @click="cancel">取消分析</button>
            <button type="button" @click="reset">重置</button>
          </div>
        </form>
        <p v-if="stage" class="access-status" role="status">
          <span v-if="busy" class="access-spinner" aria-hidden="true"></span>{{ stage }}
        </p>
        <button v-if="!sites.length && !loadingFacilities" type="button" class="access-retry" @click="initialize">加载设施</button>
        <p v-if="info" class="access-note access-selection" role="status">{{ info }}</p>
      </AnalysisFloatPanel>

      <AnalysisFloatPanel title="覆盖评价" side="right" class="access-results">
        <template v-if="result">
          <dl class="access-metrics">
            <div v-for="item in coverage" :key="item.key" :class="'rate-' + item.key" :title="item.description">
              <dt>{{ item.label }}</dt><dd>{{ item.value }}</dd>
            </div>
          </dl>
          <p class="access-scope">
            {{ evaluatedName }} <span v-if="submitted">· {{ names[submitted.method] }} · {{ fmt(submitted.threshold) }} {{ submitted.method === 'time' ? '分钟' : '米' }}</span>
          </p>
          <p class="access-note">
            {{ result.model || '无快照' }}
            <span v-if="result.model === 'M0'"> · 静态加权覆盖</span>
            <span v-if="result.model === 'M1'"> · 各场景共享全局时间权重</span>
            <span v-if="result.model === 'M2'"> · 按场景使用分时需求权重</span>
          </p>
          <dl class="access-result-details">
            <div><dt>参与设施</dt><dd>{{ fmt(result.stations.length) }} 个</dd></div>
            <div><dt>服务面积</dt><dd>{{ fmt(served) }} km²</dd></div>
            <div><dt>已覆盖需求点</dt><dd>{{ fmt(evaluated?.covered) }}<small v-if="evaluated?.covered != null"> 个</small></dd></div>
            <div><dt>有效需求点总量</dt><dd>{{ fmt(evaluated?.total) }}<small v-if="evaluated?.total != null"> 个</small></dd></div>
          </dl>
          <p v-if="result.diagnostics?.road_buffer_meter" class="access-note">
            可达道路缓冲半宽 {{ result.diagnostics.road_buffer_meter }} 米 · 静态道路成本。
            无法吸附需求点 {{ evaluated?.unsnapped ?? '—' }} 个，计入分母。
          </p>
          <details class="access-rates-info">
            <summary>指标说明</summary>
            <dl><div v-for="item in coverage" :key="item.key"><dt>{{ item.label }}</dt><dd>{{ item.description }}</dd></div></dl>
          </details>
          <section class="access-ranking">
            <div class="access-ranking-header">
              <h3>行政区空间覆盖排名</h3>
              <button type="button" :aria-expanded="tableOpen" @click="tableOpen = !tableOpen">
                {{ tableOpen ? '收起完整覆盖统计' : '查看完整覆盖统计' }}
              </button>
            </div>
            <AnalysisRankList :items="rankItems" :selected="focus" @select="inspect" />
          </section>
        </template>
        <p v-else class="access-note">开始分析后查看三项覆盖率和行政区排名。</p>
      </AnalysisFloatPanel>

      <AnalysisBottomPanel v-show="!tableOpen" v-model:open="timeOpen" v-model:height="timeHeight"
                           :resizable="Boolean(curve)" :minimum-height="20"
                           :class="{ 'access-time--compact': !curve, 'access-time--manual': curve && timeHeight != null }"
                           class="access-time" title="潜在需求覆盖时间变化">
        <template v-if="curve" #actions>
          <div class="access-time-toolbar">
            <AnalysisModeNav :model-value="String(day)" :options="dayOptions" label="需求日期类型"
                             @update:model-value="day = Number($event)" />
            <span class="access-time-readout" aria-live="off">{{ hours[hour] }} <strong>{{ pct(curve[hour], 1) }}</strong></span>
          </div>
        </template>
        <template v-if="curve">
          <AnalysisLineChart title="24 小时加权需求覆盖率" :labels="hours" :series="series" unit="%"
                             :maximum="100" :precision="2" :selected-index="hour" @pick="chooseHour" />
          <div class="access-player">
            <button type="button" @click="play">{{ playing ? '暂停' : '播放' }}</button>
            <input v-model.number="hour" type="range" min="0" max="23" step="1" aria-label="分析时刻"
                   :aria-valuetext="hours[hour]" :style="{ '--time-progress': hour / 23 * 100 + '%' }" @input="stop">
          </div>
        </template>
        <p v-else class="access-note">
          {{ result?.model === 'M0' ? '当前结果采用 M0 静态加权覆盖。' : result ? '动态需求数据不可用。' : '运行分析后查看覆盖率变化。' }}
        </p>
      </AnalysisBottomPanel>

      <AnalysisBottomPanel v-if="tableOpen" v-model:open="tableOpen" v-model:height="tableHeight"
                           class="access-table" title="行政区覆盖统计">
        <template #actions>
          <small v-if="curve">{{ dayOptions[day].label }} · {{ hours[hour] }} 加权覆盖率</small>
        </template>
        <AnalysisDataTable :rows="coverageRows" :columns="columns" label="行政区覆盖统计">
          <template #row-label="{ row }">
            <button type="button" :aria-pressed="focus === row.key" @click="inspect(row.key)">{{ row.label }}</button>
          </template>
          <template v-for="key in rateFields" #[key]="{ value }" :key="key">
            <div :class="'rate-' + key" class="access-table-rate">
              <span class="analysis-bar" aria-hidden="true"><i :style="{ width: barPercent(value) + '%' }"></i></span>
              <strong>{{ pct(value, 1) }}</strong>
            </div>
          </template>
        </AnalysisDataTable>
      </AnalysisBottomPanel>
    </div>
  </section>
</template>
