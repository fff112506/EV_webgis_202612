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
import MapView from 'ol/Map.js'
import View from 'ol/View.js'
import Feature from 'ol/Feature.js'
import Point from 'ol/geom/Point.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import { Circle, Style, Fill, Stroke } from 'ol/style.js'
import { fromLonLat } from 'ol/proj.js'
import { createTiandituLayers } from '../tianditu'
import { createWuhanBoundaryLayer } from '../wuhan-boundary'
import req from '../api/request'
const props = defineProps({ initial: String })
const sample = ref(props.initial === 'sample'),
  area = ref(''),
  year = ref(0),
  calendar = ref(''),
  sid = ref(null),
  metric = ref('orders'),
  density = ref(false)
const facilities = shallowRef(null),
  ops = shallowRef(null),
  target = ref(),
  detail = ref(null),
  error = ref(''),
  baseError = ref(''),
  loading = ref(false)
const fmt = (v) =>
  v == null
    ? '—'
    : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const all = computed(() => facilities.value?.stations || [])
const rows = computed(() =>
  (facilities.value?.areas || [])
    .map((a) => {
      const count = all.value.filter((s) => s.district === a.name).length
      return {
        ...a,
        count,
        density: a.km2 > 0 ? count / a.km2 : null,
        share: all.value.length ? (100 * count) / all.value.length : null,
      }
    })
    .sort((a, b) =>
      density.value ? b.density - a.density : b.count - a.count,
    ),
)
const visible = computed(() =>
  all.value.filter((s) => !area.value || s.district === area.value),
)
const km = computed(() =>
  rows.value
    .filter((a) => !area.value || a.name === area.value)
    .reduce((n, a) => n + a.km2, 0),
)
const ranked = computed(() =>
  [...(ops.value?.stations || [])].sort(
    (a, b) => (b[metric.value] ?? -1) - (a[metric.value] ?? -1),
  ),
)
const catalog = shallowRef(null),
  catalogError = ref('')
const sampleAreas = computed(() =>
  [...new Set((catalog.value || []).map((s) => s.district).filter(Boolean))]
    .sort()
    .map((name) => ({ name })),
)
async function directory() {
  catalogError.value = ''
  try {
    catalog.value = (
      await req.get('/api/v1/supply-analysis/stations', {
        signal: lifecycle.signal,
        timeout: 30000,
      })
    ).data
  } catch {
    catalogError.value = '样本站点目录加载失败'
  }
}
const chosen = computed(() => ranked.value.find((s) => s.id === sid.value))
const unit = computed(() => (metric.value === 'orders' ? '笔' : 'kWh'))
const source = new VectorSource(),
  boundaries = new VectorSource()
let map, controller
const lifecycle = new AbortController()
async function base() {
  baseError.value = ''
  try {
    facilities.value = (
      await req.get('/api/v1/supply-analysis/facilities', {
        signal: lifecycle.signal,
        timeout: 60000,
      })
    ).data
  } catch {
    baseError.value = '设施名录加载失败'
  }
}
async function load() {
  controller?.abort()
  detail.value = null
  error.value = ''
  if (!sample.value) return
  const local = new AbortController()
  controller = local
  loading.value = true
  try {
    const r = await req.get('/api/v1/supply-analysis/operations', {
      params: {
        area: area.value,
        year: year.value,
        calendar: calendar.value,
        station: sid.value,
      },
      signal: local.signal,
      timeout: 130000,
    })
    if (!local.signal.aborted) ops.value = r.data
  } catch {
    if (!local.signal.aborted)
      error.value = ops.value
        ? '运营统计加载失败，显示上次成功结果'
        : '运营统计加载失败'
  } finally {
    if (!local.signal.aborted) loading.value = false
  }
}
watch([area, year, calendar, sample], () => {
  sid.value = null
  detail.value = null
})
watch([area, year, calendar, sample, sid], load)
function paint() {
  source.clear()
  const active = new Map(ranked.value.map((r) => [r.id, r]))
  const points = sample.value
    ? (catalog.value || [])
        .filter(
          (r) =>
            (!area.value || r.district === area.value) &&
            r.lng >= 113 &&
            r.lng <= 116 &&
            r.lat >= 29 &&
            r.lat <= 32,
        )
        .map((site) => ({
          r: {
            ...site,
            ...active.get(site.id),
            coordinates: [site.lng, site.lat],
          },
          xy: [site.lng, site.lat],
        }))
    : visible.value.map((r) => ({ r, xy: r.coordinates }))
  const max = Math.max(1, ...ranked.value.map((r) => r[metric.value] || 0))
  for (const { r, xy } of points) {
    const f = new Feature(new Point(fromLonLat(xy)))
    f.set('row', r)
    const station = sample.value && r.orders > 0
    f.setStyle(
      new Style({
        zIndex: station ? 2 : 1,
        image: new Circle({
          radius: station
            ? 5 + 14 * Math.sqrt((r[metric.value] || 0) / max)
            : 4,
          fill: new Fill({
            color: station
              ? sid.value === r.id
                ? '#f79d35'
                : '#007eafc9'
              : sample.value
                ? '#80909b99'
                : '#009b92cc',
          }),
          stroke: new Stroke({ color: '#fff', width: 1 }),
        }),
      }),
    )
    source.addFeature(f)
  }
}
watch([catalog, visible, ranked, metric, sample, sid], paint)
function locate() {
  const feature = boundaries
    .getFeatures()
    .find((f) => f.get('name') === area.value)
  const extent = feature?.getGeometry().getExtent() || source.getExtent()
  if (map && Number.isFinite(extent[0]))
    map.getView().fit(extent, { padding: [30, 30, 30, 30], maxZoom: 13 })
}
watch(area, () => nextTick(locate))
watch(sample, (mode) => {
  if (mode && !catalog.value) directory()
  if (!mode && !facilities.value) base()
})
onMounted(async () => {
  map = new MapView({
    target: target.value,
    layers: [
      ...createTiandituLayers(),
      new VectorLayer({
        source: boundaries,
        style: new Style({
          stroke: new Stroke({ color: '#398698', width: 1 }),
        }),
      }),
      createWuhanBoundaryLayer(),
      new VectorLayer({ source }),
    ],
    view: new View({ center: fromLonLat([114.3, 30.58]), zoom: 10 }),
  })
  map.on('singleclick', (e) =>
    map.forEachFeatureAtPixel(e.pixel, (f) => {
      const r = f.get('row')
      if (r) {
        if (sample.value && r.orders > 0) sid.value = r.id
        else detail.value = r
        return true
      }
    }),
  )
  req
    .get('/api/community/districts', { signal: lifecycle.signal })
    .then((r) => {
      boundaries.addFeatures(
        new GeoJSON().readFeatures(r, { featureProjection: 'EPSG:3857' }),
      )
      if (area.value) locate()
    })
    .catch(() => {})
  load()
  await (sample.value ? directory() : base())
  await nextTick()
  locate()
})
onBeforeUnmount(() => {
  controller?.abort()
  lifecycle.abort()
  map?.dispose()
})
function line(values, scale) {
  const max = scale || Math.max(1, ...values)
  return values
    .map((v, i) =>
      [(i * 300) / Math.max(1, values.length - 1), 58 - (55 * v) / max].join(
        ',',
      ),
    )
    .join(' ')
}
</script>
<template>
  <section class="supply">
    <header>
      <h1>充电设施供给分析</h1>
      <button :aria-pressed="!sample" @click="sample = false">
        全域设施供给</button
      ><button :aria-pressed="sample" @click="sample = true">
        样本站点运营
      </button>
    </header>
    <div class="columns">
      <aside>
        <label
          >行政区<select v-model="area">
            <option value="">武汉市全域</option>
            <option v-for="r in sample ? sampleAreas : rows">
              {{ r.name }}
            </option>
          </select></label
        >
        <template v-if="sample"
          ><label
            >年份<select v-model="year">
              <option :value="0">全部年份</option>
              <option
                v-for="y in ops?.years || (year ? [year] : [])"
                :value="y"
              >
                {{ y }}
              </option>
            </select></label
          >
          <label
            >日期类型<select v-model="calendar">
              <option value="">全部日期</option>
              <option v-for="v in ['工作日', '周末', '节假日']">{{ v }}</option>
            </select></label
          >
          <p>节假日优先，调休上班日计入工作日。</p>
          <template v-if="ops"
            ><article>
              订单总量<b>{{ fmt(ops.orders) }} 笔</b>
            </article>
            <article>
              充电总量<b>{{ fmt(ops.energy) }} kWh</b>
            </article>
            <article>
              可定位样本站点<b
                >{{ sid == null ? ranked.length : Number(!!chosen) }} 个</b
              >
            </article>
            <p>
              成功关联 {{ ops.linked }} 笔 · 未关联
              {{ ops.unmatched }} 笔（其中缺站点 ID {{ ops.missing_id }} 笔） ·
              已关联但无法定位 {{ ops.unlocated }} 笔 · 缺时间
              {{ ops.undated }} 笔 · 缺电量 {{ ops.orders - ops.measured }} 笔
            </p></template
          ></template
        >
        <template v-else-if="facilities"
          ><article>
            公共充电设施 POI<b>{{ fmt(visible.length) }} 个</b>
          </article>
          <article>
            占全市名录<b
              >{{
                fmt(all.length ? (100 * visible.length) / all.length : null)
              }}%</b
            >
          </article>
          <article>
            设施密度<b>{{ fmt(km ? visible.length / km : null) }} 个/km²</b>
          </article>
          <p>采用首页充电站 POI 筛选口径。</p></template
        >
        <p v-if="sample && catalogError">
          {{ catalogError }} <button @click="directory">重试</button>
        </p>
        <p v-if="!sample && baseError">
          {{ baseError }} <button @click="base">重试</button>
        </p>
        <p v-if="loading && sample">
          正在读取或构建运营统计，首次加载需聚合历史订单…
        </p>
        <p v-if="error">{{ error }} <button @click="load">重试</button></p>
        <p v-if="sample && ops && !ops.orders">当前范围无订单</p>
      </aside>
      <main>
        <div ref="target" class="map"></div>
        <div v-if="sample" class="switch">
          <button
            v-for="(name, k) in { orders: '订单量', energy: '充电量' }"
            :aria-pressed="metric === k"
            @click="metric = k"
          >
            {{ name }}
          </button>
        </div>
        <div v-if="detail" class="info">
          {{ detail.name }} · {{ detail.district }} ·
          {{ detail.coordinates?.join(', ') }}
          <button @click="detail = null">关闭</button>
        </div>
      </main>
      <aside>
        <template v-if="!sample"
          ><h2>行政区设施排名</h2>
          <button @click="density = !density">
            {{ density ? '按密度' : '按数量' }} ⇄</button
          ><button class="row" v-for="r in rows" @click="area = r.name">
            {{ r.name }} <b>{{ fmt(density ? r.density : r.count) }}</b>
          </button></template
        >
        <template v-else-if="chosen"
          ><h2>{{ chosen.name }}</h2>
          <button @click="sid = null">清除站点选择</button>
          <article>
            日均充电量<b
              >{{
                fmt(ops.days && ops.measured ? ops.energy / ops.days : null)
              }}
              kWh</b
            >
          </article>
          <article>
            单均充电量<b
              >{{ fmt(ops.measured ? ops.energy / ops.measured : null) }} kWh</b
            >
          </article>
          <p>
            按有电量记录的订单计算单均值。订单最活跃时段
            {{ ops.hourly.indexOf(Math.max(...ops.hourly)) }} 时。
          </p></template
        >
        <template v-else
          ><h2>样本站点排名</h2>
          <button class="row" v-for="r in ranked" @click="sid = r.id">
            {{ r.name }} <b>{{ fmt(r[metric]) }} {{ unit }}</b>
          </button></template
        >
      </aside>
    </div>
    <section class="bottom" v-if="!sample && facilities">
      <h2>行政区设施统计</h2>
      <table>
        <tr>
          <th
            v-for="s in [
              '行政区',
              '设施数量',
              '面积 km²',
              '密度 个/km²',
              '占全市 %',
            ]"
          >
            {{ s }}
          </th>
        </tr>
        <tr
          v-for="r in rows.filter((r) => !area || r.name === area)"
          @click="area = r.name"
        >
          <td
            v-for="v in [
              r.name,
              r.count,
              fmt(r.km2),
              fmt(r.density),
              fmt(r.share),
            ]"
          >
            {{ v }}
          </td>
        </tr>
      </table>
    </section>
    <section class="bottom" v-if="sample && ops">
      <div class="charts">
        <section>
          <h2>月度趋势 · {{ unit }}</h2>
          <svg viewBox="0 0 300 62">
            <polyline :points="line(ops.monthly.map((r) => r[metric]))" /></svg
          ><small v-for="r in ops.monthly"
            >{{ r.month }} · {{ fmt(r[metric]) }}　</small
          >
        </section>
        <section>
          <h2>订单发生规律 · 0 至 23 时</h2>
          <svg viewBox="0 0 300 62">
            <polyline :points="line(ops.hourly)" />
          </svg>
          <div v-for="(v, k) in ops.profiles">
            {{ k
            }}<svg viewBox="0 0 300 62">
              <polyline
                :points="
                  line(v, Math.max(1, ...Object.values(ops.profiles).flat()))
                "
              />
            </svg>
          </div>
        </section>
        <section>
          <h2>充电时长分布</h2>
          <p v-for="(v, i) in ops.duration">
            {{
              ['不足30分钟', '30–60分钟', '1–2小时', '2小时及以上', '时长未知'][
                i
              ]
            }}　{{ fmt(v) }} 笔
          </p>
        </section>
        <section>
          <h2>周内订单时段 · 0 至 23 时</h2>
          <div class="heat" v-for="(row, i) in ops.matrix">
            周{{ '一二三四五六日'[i]
            }}<i
              v-for="(v, h) in row"
              :title="h + '时 ' + v + '笔'"
              :style="{
                opacity: 0.12 + (0.88 * v) / Math.max(1, ...ops.matrix.flat()),
              }"
            ></i>
          </div>
        </section>
      </div>
      <p v-if="chosen">
        运营连续性 · {{ ops.period.join(' 至 ') }} · 所选日期类型共
        {{ ops.days }} 天（日均分母），有订单 {{ ops.active }} 天，未观测到订单
        {{ ops.days - ops.active }} 天。
      </p>
      <template v-else
        ><h2>行政区月度统计 · {{ unit }}</h2>
        <p v-for="(months, k) in ops.regional">
          {{ k }}　<span v-for="m in months"
            >{{ m.month }} · {{ fmt(m[metric]) }}　</span
          >
        </p></template
      >
    </section>
  </section>
</template>
<style scoped>
.supply {
  background: #081621;
  color: #dfedf2;
  height: 100dvh;
  min-height: 0;
  overflow-y: auto;
  overflow-x: clip;
  padding: 15px;
  font: 14px/1.5 system-ui;
}
.supply header,
.switch,
.row {
  display: flex;
  align-items: center;
  gap: 8px;
}
h1 {
  font-size: 21px;
  margin: 0 24px 0 0;
}
h2 {
  font-size: 16px;
}
.columns {
  display: grid;
  grid-template-columns: 230px minmax(300px, 1fr) 280px;
  gap: 12px;
  margin: 14px 0;
}
.columns > *,
.bottom {
  background: #10222f;
  border: 1px solid #284453;
  border-radius: 9px;
  padding: 16px;
}
.columns > * {
  height: 54vh;
  min-height: 420px;
  min-width: 0;
  overflow: hidden;
}
.columns aside { height:auto; overflow:visible; overflow-wrap:anywhere; }
.columns main { position:sticky; top:0;
  padding: 0;
  background: #dce9e9;
}
.map {
  height: 100%;
}
.switch,
.info {
  position: absolute;
  right: 12px;
  top: 12px;
}
.info {
  top: auto;
  bottom: 20px;
  background: #123;
  padding: 10px;
}
label,
select,
b {
  display: block;
}
select,
button {
  background: #183542;
  border: 1px solid #315363;
  color: #dfedf2;
  padding: 7px;
  border-radius: 5px;
  cursor: pointer;
}
select {
  width: 100%;
  margin-bottom: 10px;
}
button[aria-pressed='true'] {
  background: #116e77;
}
.row {
  width: 100%;
  justify-content: space-between;
  margin: 5px 0;
}
article {
  padding: 12px;
  margin-top: 9px;
  background: #153440;
  border-radius: 6px;
}
article b {
  color: #64dfcf;
  font-size: 21px;
}
p,
small {
  color: #adc5cd;
}
table {
  width: 100%;
  border-collapse: collapse;
  text-align: left;
}
td,
th {
  padding: 6px;
  border-bottom: 1px solid #264251;
}
.charts {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}
.charts svg {
  display: block;
  width: 100%;
  height: 46px;
}
.charts polyline {
  stroke: #54d9c7;
  stroke-width: 2;
  fill: none;
}
.heat {
  display: grid;
  grid-template-columns: 34px repeat(24, 1fr);
  gap: 1px;
  margin: 3px 0;
}
.heat i {
  background: #52dec3;
}
.supply header {
  flex-wrap: wrap;
}
@media (max-width: 900px) {
  .columns {
    grid-template-columns: 1fr;
  }
  .charts {
    grid-template-columns: 1fr 1fr;
  }
}
.bottom { min-width:0; overflow-wrap:anywhere }
:global(.analysis-shell:has(> .supply) > .analysis-tabs){position:static;transform:none;width:100%;overflow:auto}
:global(.analysis-shell:has(> .supply)){height:100dvh;display:flex;flex-direction:column;overflow:hidden}
.supply{flex:1}
</style>
