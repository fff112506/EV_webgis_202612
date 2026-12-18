<script setup>
import {
  ref,
  shallowRef,
  computed,
  onMounted,
  onBeforeUnmount,
  watch,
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
const target = ref(),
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
  panel = ref(true)
const labels = ['设施点位', '服务范围', '已覆盖需求', '未覆盖需求']
const names = { straight: '直线距离', distance: '路网距离', time: '路网时间' }
const fmt = (v) =>
  v == null ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const pct = (a, b) => (a != null && b ? fmt((100 * a) / b) + '%' : '—')
const selected = computed(() =>
  result.value?.regions.find((r) => r.id === focus.value),
)
const evaluated = computed(
  () => selected.value?.evaluation || result.value?.evaluation,
)
const curve = computed(() => evaluated.value?.curves?.[day.value])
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
const geo = new GeoJSON(),
  sources = labels.map(() => new VectorSource())
const circle = (color, r) =>
  new Style({
    image: new Circle({
      radius: r,
      fill: new Fill({ color }),
      stroke: new Stroke({ color: 'white', width: 0.6 }),
    }),
  })
const styles = [
  circle('#305586', 4),
  new Style({
    fill: new Fill({ color: '#139f9a44' }),
    stroke: new Stroke({ color: '#168a86', width: 1.2 }),
  }),
  circle('#17865d', 3),
  circle('#ba554e', 3),
]
const highlighted = circle('#ffac24', 7)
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
function fit(ext) {
  if (ext && Number.isFinite(ext[0]))
    map
      .getView()
      .fit(ext, { padding: [35, 35, 35, 35], duration: 200, maxZoom: 14 })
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
    sites.value = s
    regions.value = geo.readFeatures(b, { featureProjection: 'EPSG:3857' })
    districtSource.clear()
    districtSource.addFeatures(regions.value)
    sources[0].clear()
    sources[0].addFeatures(s.map((r) => point(r.lng, r.lat, r)))
    fit(sources[0].getExtent())
    stage.value = ''
  } catch {
    stage.value = '设施或区界加载失败，请重试'
  }
}
onMounted(() => {
  map = new OlMap({
    target: target.value,
    view: new View({ center: fromLonLat([114.3, 30.58]), zoom: 10 }),
    layers: [
      ...createTiandituLayers(),
      new VectorLayer({source:districtSource,style:new Style({stroke:new Stroke({color:"#5b859c",width:1})})}),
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
  fit(sources[1].getExtent())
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
    const { id } = await req.post('/api/v1/coverage/jobs', {
      area: area.value || null,
      ids: scope.value === 'picked' ? picked.value : null,
      district: scope.value === 'district' ? district.value : null,
      method: method.value,
      threshold: threshold.value,
    })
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
  focus.value = null
  area.value = ''
  scope.value = 'all'
  district.value = ''
  picked.value = []
  info.value = ''
  method.value = 'straight'
  threshold.value = 1000
  sources.slice(1).forEach((s) => s.clear())
  fit(sources[0].getExtent())
  stage.value = ''
}
function inspect(id) {
  focus.value = focus.value === id ? null : id
  if (focus.value != null) locate(id)
  else fit(sources[1].getExtent())
}
onBeforeUnmount(() => {
  cancel()
  lifetime.abort()
  map.dispose()
})
</script>
<template>
  <section class="access">
    <h1>充电设施空间可达性分析</h1>
    <div class="grid">
      <aside>
        <h2>分析参数</h2>
        <label
          >需求评价区域<select v-model="area">
            <option value="">武汉市全域</option>
            <option v-for="r in regions" :value="r.get('id')">
              {{ r.get('name') }}
            </option>
          </select></label
        >
        <label
          >设施范围<select v-model="scope">
            <option value="all">全部设施</option>
            <option value="district">指定区域设施</option>
            <option value="picked">地图选择设施</option>
          </select></label
        >
        <select v-if="scope === 'district'" v-model="district">
          <option value="">请选择设施所在区</option>
          <option v-for="r in regions">{{ r.get('name') }}</option>
        </select>
        <p v-if="scope === 'picked'">
          已选择 {{ picked.length }} 个，点击设施切换
        </p>
        <label
          >分析方式<select v-model="method">
            <option v-for="(name, k) in names" :value="k">{{ name }}</option>
          </select></label
        >
        <label
          >服务阈值（{{ method === 'time' ? '分钟' : '米' }}）<input
            type="number"
            min="1"
            v-model.number="threshold" /></label
        ><button
          v-for="n in method === 'time'
            ? [5, 10, 15, 20]
            : [500, 1000, 2000, 3000]"
          @click="threshold = n"
        >
          {{ n }}
        </button>
        <p>
          <button :disabled="busy" @click="analyze">开始分析</button
          ><button :disabled="!busy" @click="cancel">取消</button
          ><button @click="reset">重置</button>
        </p>
        <p role="status">{{ stage }}</p>
        <button v-if="!sites.length" @click="initialize">加载设施</button>
        <p>{{ info }}</p>
      </aside>
      <main>
        <div class="map" ref="target"></div>
        <div class="controls">
          <button @click="panel = !panel">图层 {{ panel ? '▴' : '▾' }}</button
          ><template v-if="panel"
            ><label v-for="(name, i) in labels"
              ><input type="checkbox" v-model="layers[i]" /><i
                :style="{
                  color: ['#5486ba', '#179992', '#17865d', '#ba554e'][i],
                }"
                >●</i
              >
              {{ name }}</label
            ><button @click="fit(sources[1].getExtent())">
              定位服务范围
            </button></template
          >
        </div>
        <div class="time">
          <h2>潜在需求覆盖时间变化</h2>
          <template v-if="curve"
            ><button
              v-for="(s, i) in ['工作日', '周末']"
              :aria-pressed="day === i"
              @click="day = i"
            >
              {{ s }}
            </button>
            {{ hour }} 时 · {{ pct(curve[hour], 1) }}
            <svg
              viewBox="0 0 460 100"
              preserveAspectRatio="none"
              @click="
                hour = Math.min(
                  23,
                  Math.max(
                    0,
                    Math.round(
                      ($event.offsetX / $event.currentTarget.clientWidth) * 23,
                    ),
                  ),
                )
              "
            >
              <polyline
                fill="none"
                stroke="#4cdbcc"
                stroke-width="3"
                :points="
                  curve
                    .flatMap((v, i) =>
                      v == null ? [] : [i * 20 + ',' + (98 - 96 * v)],
                    )
                    .join(' ')
                "
              />
            </svg>
            <input
              type="range"
              min="0"
              max="23"
              v-model.number="hour"
              @input="stop"
            /><button @click="play">
              {{ playing ? '暂停' : '播放' }}
            </button></template
          >
          <p v-else>
            {{
              result?.model === 'M0'
                ? 'M0 静态加权覆盖'
                : result
                  ? '动态需求数据不可用'
                  : '运行分析后查看覆盖率'
            }}
          </p>
        </div>
      </main>
      <aside>
        <h2>覆盖评价</h2>
        <template v-if="result"
          ><small
            >{{ selected?.name || '本次评价范围' }} ·
            {{ result.model || '无快照' }}</small
          >
          <p>
            参与设施 <b>{{ result.stations.length }}</b>
          </p>
          <p>
            服务面积 <b>{{ fmt(served) }} km²</b>
          </p>
          <p>
            空间覆盖率 <b>{{ pct(served, totalArea) }}</b>
          </p>
          <p>
            已覆盖需求点
            <b>{{ fmt(evaluated?.covered) }} / {{ fmt(evaluated?.total) }}</b>
          </p>
          <p>
            需求点覆盖率 <b>{{ pct(evaluated?.covered, evaluated?.total) }}</b>
          </p>
          <p>
            加权需求覆盖率
            <b>{{ pct(curve ? curve[hour] : evaluated?.static, 1) }}</b>
          </p>
          <p v-if="result.diagnostics.road_buffer_meter">
            可达道路缓冲半宽 {{ result.diagnostics.road_buffer_meter }} 米 ·
            静态道路成本。无法吸附需求点
            {{ evaluated?.unsnapped ?? '—' }} 个，计入分母。
          </p>
          <p v-if="result.model === 'M1'">各场景共享全局时间权重。</p>
          <h2>行政区空间覆盖排名</h2>
          <button class="rank" v-for="r in ranking" @click="inspect(r.id)">
            {{ r.name }}　{{ pct(r.served, r.area) }}
          </button></template
        >
      </aside>
    </div>
    <section class="table">
      <h2>行政区覆盖统计</h2>
      <table>
        <tr>
          <th
            v-for="s in [
              '行政区',
              '区域 km²',
              '覆盖 km²',
              '空间覆盖率',
              '已覆盖 / 有效点',
              '需求点覆盖率',
              '加权覆盖率',
            ]"
          >
            {{ s }}
          </th>
        </tr>
        <tr v-for="r in ranking" @click="inspect(r.id)">
          <td>{{ r.name }}</td>
          <td>{{ fmt(r.area) }}</td>
          <td>{{ fmt(r.served) }}</td>
          <td>{{ pct(r.served, r.area) }}</td>
          <td>
            {{ fmt(r.evaluation?.covered) }} / {{ fmt(r.evaluation?.total) }}
          </td>
          <td>{{ pct(r.evaluation?.covered, r.evaluation?.total) }}</td>
          <td>
            {{
              pct(
                r.evaluation?.curves
                  ? r.evaluation.curves[day][hour]
                  : r.evaluation?.static,
                1,
              )
            }}
          </td>
        </tr>
      </table>
    </section>
  </section>
</template>
<style scoped>
.access {
  height: 100dvh;
  overflow-y: auto;
  overflow-x: clip;
  padding: 16px;
  background: #081621;
  color: #deedf4;
  font: 14px/1.5 system-ui;
}
.grid {
  display: grid;
  grid-template-columns: minmax(190px, 19%) minmax(0, 1fr) minmax(210px, 22%);
  gap: 12px;
}
.grid > *,
.table {
  background: #102330;
  padding: 14px;
  border: 1px solid #29404d;
  border-radius: 8px;
  min-width: 0;
}
h1 {
  font-size: 21px;
}
h2 {
  font-size: 16px;
}
main {
  position: relative;
}
.map {
  height: 55vh;
  min-height: 320px;
  background: #dae5e9;
}
.controls {
  position: absolute;
  right: 24px;
  top: 24px;
  background: #142d3eeb;
  padding: 7px;
}
.controls label,
label,
select,
.rank {
  display: block;
}
select,
input[type='number'] {
  width: 100%;
  margin: 5px 0 12px;
}
button,
select,
input {
  background: #183947;
  color: inherit;
  border: 1px solid #375767;
  border-radius: 4px;
  padding: 6px;
}
button {
  cursor: pointer;
}
button:disabled {
  opacity: 0.5;
}
b,
[aria-pressed='true'] {
  color: #56d9c7;
}
svg {
  display: block;
  height: 80px;
  width: 100%;
  cursor: pointer;
}
.time input {
  width: 80%;
}
.table {
  margin-top: 12px;
}
table {
  width: 100%;
  border-collapse: collapse;
}
td,
th {
  text-align: left;
  border-bottom: 1px solid #28434d;
  padding: 7px;
}
.rank {
  width: 100%;
  text-align: left;
}
:global(.analysis-shell:has(> .access)) {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow: hidden;
}
:global(.analysis-shell:has(> .access) > .analysis-tabs) {
  position: static;
  transform: none;
  overflow: auto;
}
.access {
  flex: 1;
}
@media (max-width: 850px) {
  .grid {
    grid-template-columns: 1fr;
  }
  .table {
    overflow-x: auto;
  }
}
</style>
