<script setup>
import { computed, ref, shallowRef, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import request from '../api/request'
import {
  areaKey,
  category,
  scenes,
  colors,
  sum,
  basicStats,
  prepareAtlas,
  potentialStats,
} from '../demand-analysis'
import { demandMap, ramp } from '../demand-map'

defineProps({ embedded: Boolean })
const emit = defineEmits(['orders'])
function openOrders() {
  pause()
  if (window.parent !== window && window.parent.openChargingModule)
    window.parent.openChargingModule('orders')
  else emit('orders')
}
const potential = ref(false),
  area = ref(''),
  kind = ref(''),
  scene = ref(''),
  day = ref(0),
  hour = ref(8)
const raw = shallowRef(null),
  atlas = shallowRef(null),
  districts = shallowRef([])
const target = ref(),
  selected = ref(null),
  busy = ref(false),
  error = ref(''),
  warning = ref(false),
  missing = ref(0)
const playing = ref(false),
  meta = computed(() => atlas.value?.meta)
const dynamic = computed(() => potential.value && meta.value?.dynamic_supported)
const names = computed(() => {
  const labels = new Map()
  for (const p of raw.value || [])
    if (p.district && p.district_id != null) labels.set(areaKey(p.district_id), p.district)
  for (const f of districts.value) labels.set(areaKey(f.properties.id), f.properties.name)
  return labels
})
const districtName = (id) => names.value.get(id) || (id === 'unknown' ? '未标注区域' : '行政区 ' + id)
const areas = computed(() => {
  const ids = new Set(names.value.keys())
  for (const r of raw.value || []) ids.add(areaKey(r.district_id))
  for (const [id] of atlas.value?.counts || []) ids.add(areaKey(id))
  return [...ids].sort((a, b) => a.localeCompare(b, 'zh', { numeric: true }))
})
const categories = computed(() =>
  [...new Set((raw.value || []).map(category))].sort((a, b) => a.localeCompare(b, 'zh')),
)
const color = (k) => {
  const i = potential.value ? Object.keys(scenes).indexOf(k) : categories.value.indexOf(k)
  return colors[i] || 'hsl(' + Math.round((i * 137.51) % 360) + ' 63% 47%)'
}
const result = computed(() =>
  potential.value
    ? atlas.value && potentialStats(atlas.value, area.value, scene.value, day.value, hour.value)
    : raw.value && basicStats(raw.value, area.value, kind.value),
)
const categoryTotal = computed(() => sum(result.value?.categories || []))
const fmt = (n) => n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const pct = (n, total) => (total ? ((100 * n) / total).toFixed(1) + '%' : '—')
const clock = (h) => String(h).padStart(2, '0') + ':00'
const chart = computed(() => {
  const series = result.value?.curve || []
  const peak = Math.max(...series) || 1
  return series.map((v, h) => ({ x: (h * 1000) / 23, y: 88 - (78 * v) / peak, v }))
})
const line = computed(() => chart.value.map((p) => p.x + ',' + p.y).join(' '))
const modelText = {
  M0: '静态 POI 权重 · 无分时变化',
  M1: '真实订单 · 场景共享全局时间规律',
  M2: '真实订单 · 分场景时间权重',
}
let map,
  timer,
  controller,
  observer,
  initialized = false
const boundaryController = new AbortController()
function pause() {
  clearInterval(timer)
  playing.value = false
}
function toggle() {
  if (playing.value) return pause()
  if (!dynamic.value) return
  playing.value = true
  timer = setInterval(() => {
    hour.value = (hour.value + 1) % 24
  }, 1300)
}
function choose(h) {
  pause()
  hour.value = h
}
function pickRow(isArea, key) {
  if (isArea) return pickArea(key)
  const filter = potential.value ? scene : kind
  filter.value = filter.value === key ? '' : key
}
function pickArea(id) {
  area.value = area.value === id ? '' : id
}
function reset() {
  pause()
  area.value = ''
  kind.value = ''
  scene.value = ''
  day.value = 0
  hour.value = 8
  selected.value = null
  nextTick(() => map?.locate(''))
}
async function load(force = false) {
  controller?.abort()
  const ctrl = new AbortController()
  controller = ctrl
  const mode = potential.value
  const dest = mode ? atlas : raw
  error.value = ''
  busy.value = false
  if (dest.value && !force) return
  busy.value = true
  try {
    const response = await request.get('/api/v1/demand/dynamic/' + (mode ? 'atlas' : 'base'), {
      signal: ctrl.signal,
      timeout: 25000,
    })
    if (ctrl.signal.aborted) return
    if (response.code !== 0 || (!mode && !Array.isArray(response.data))) throw Error()
    dest.value = mode ? prepareAtlas(response.data) : response.data
    if (!dynamic.value) pause()
    if (!mode && kind.value && !categories.value.includes(kind.value)) kind.value = ''
  } catch (e) {
    if (!ctrl.signal.aborted)
      error.value =
        (dest.value ? '更新失败，保留上次结果。' : '') +
        (e.message.includes('缓存') || e.message.includes('需求')
          ? e.message
          : '数据加载失败，请检查后端服务和本地缓存后重试。')
  } finally {
    if (!ctrl.signal.aborted) busy.value = false
  }
}
watch(potential, () => {
  pause()
  kind.value = ''
  scene.value = ''
  selected.value = null
  load()
})
watch(area, (id) => nextTick(() => map?.locate(id)))
watch(
  result,
  (r) => {
    selected.value = null
    missing.value = map?.show(r?.points || [], color, r?.ceiling) || 0
    if (r && !initialized && r.points.length) {
      map?.locate(area.value)
      initialized = true
    }
  },
  { flush: 'post' },
)
onMounted(() => {
  map = demandMap(
    target.value,
    (p) => (selected.value = p),
    () => (warning.value = true),
  )
  request
    .get('/api/community/districts', { signal: boundaryController.signal, timeout: 12000 })
    .then((json) => {
      if (!map) return
      map.districts(json)
      districts.value = json.features
      if (area.value) map.locate(area.value)
    })
    .catch(() => (warning.value = true))
  observer = new IntersectionObserver((entries) => {
    if (!entries[0].isIntersecting) pause()
  })
  observer.observe(target.value)
  load()
})
onBeforeUnmount(() => {
  pause()
  observer?.disconnect()
  controller?.abort()
  boundaryController.abort()
  map?.dispose()
  map = null
})
</script>

<template>
  <section class="demand" :class="{ standalone: !embedded }">
    <header>
      <h1><i></i>充电需求分析</h1>
      <div class="tabs">
        <button :aria-pressed="!potential" @click="potential = false">基础数据分析</button>
        <button :aria-pressed="potential" @click="potential = true">潜在需求分析</button>
      </div>
      <a href="?view=orders" @click.prevent="openOrders">每日订单分布 ↗</a>
    </header>
    <div class="workspace">
      <aside class="control panel">
        <h2>分析范围 <button class="link" @click="reset">重置筛选</button></h2>
        <label
          >行政区<select v-model="area">
            <option value="">武汉市全域</option>
            <option v-for="id in areas" :key="id" :value="id">{{ districtName(id) }}</option>
          </select></label
        >
        <template v-if="potential">
          <label
            >需求场景<select v-model="scene">
              <option value="">全部场景</option>
              <option v-for="(name, k) in scenes" :key="k" :value="k">{{ name }}</option>
            </select></label
          >
          <div class="tabs">
            <button
              v-for="(name, i) in ['工作日', '周末']"
              :key="i"
              :disabled="!dynamic"
              :aria-pressed="day === i"
              @click="day = i"
            >
              {{ name }}
            </button>
          </div>
        </template>
        <label v-else
          >原始 POI 类别<select v-model="kind">
            <option value="">全部类别</option>
            <option v-for="k in categories" :key="k">{{ k }}</option>
          </select></label
        >
        <h2>核心指标</h2>
        <div v-if="result" class="metrics">
          <article>
            {{ potential ? '有效需求点' : '原始 POI 数量'
            }}<strong>{{ fmt(result.count) }} <small>个</small></strong>
          </article>
          <article>
            {{ potential ? '潜在需求总强度' : 'POI 类别数量'
            }}<strong
              >{{ potential ? fmt(result.value) : result.categories.length }}
              <small>{{ potential ? '指数' : '类' }}</small></strong
            >
          </article>
          <article>
            {{ potential ? '占全市同场景强度' : '占全市原始 POI'
            }}<strong>{{ pct(result.value, result.denominator) }}</strong>
          </article>
        </div>
        <footer>
          <template v-if="potential && meta"
            ><b>{{ meta.model_type }}</b> {{ modelText[meta.model_type] }}
            <p>相对潜在需求指数，不代表订单量或充电量。</p>
            <p v-if="!meta.sources?.includes('public.charging_station')">
              缺少站点缓存，同址排除仅依据 POI 标签。
            </p></template
          >
          <template v-else-if="!potential"
            >来源 · charging_demand
            <p>按检索关键词统计，缺失时使用 POI 类型。保留停车等原始记录。</p></template
          >
          <button class="link" :disabled="busy" @click="load(true)">↻ 重新加载</button>
        </footer>
      </aside>
      <main>
        <div class="map panel">
          <div ref="target" class="target"></div>
          <div class="maplabel">
            {{ area ? districtName(area) : '武汉市全域' }} ·
            {{ potential ? scenes[scene] || '综合需求' : kind || '全部 POI' }}
            {{ dynamic ? clock(hour) : '' }}
          </div>
          <button class="locate" @click="map.locate(area)" title="定位至当前范围">◎ 定位</button>
          <div
            v-if="busy || error || !result?.count || (!busy && potential && result.value === 0)"
            class="notice"
            role="status"
          >
            {{
              busy
                ? '正在加载分析数据…'
                : error ||
                  (result?.count ? '当前时段潜在需求指数为零' : result ? '当前范围暂无数据' : '数据不可用')
            }}
            <button v-if="error && !busy" @click="load(true)">重试</button>
          </div>
          <div v-if="warning || missing" class="warning">
            {{ warning ? '部分底图或区界未加载 ' : '' }}{{ missing ? missing + ' 个点缺少可用坐标' : '' }}
          </div>
          <div class="legend" v-if="result">
            <template v-if="potential"
              >潜在需求强度 <small>低</small
              ><i :style="{ background: 'linear-gradient(90deg,' + ramp.join(',') + ')' }"></i
              ><small>高</small></template
            >
            <template v-else
              ><span v-for="r in result.categories" :key="r.key"
                ><em :style="{ background: color(r.key) }"></em>{{ r.key }}</span
              ></template
            >
          </div>
          <div v-if="selected" class="detail">
            <button @click="selected = null">×</button>
            <strong>{{ selected.poi_name || '未记录名称' }}</strong>
            <p>
              {{ selected.district || districtName(areaKey(selected.district_id)) }} ·
              {{ category(selected) }}
            </p>
            {{ selected.poi_type || '类型未标注' }}
          </div>
        </div>
        <section v-if="potential && result" class="panel time">
          <h2>
            {{ dynamic ? '24 小时需求变化' : '静态潜在需求' }}
            <span v-if="dynamic">{{ clock(hour) }} · {{ fmt(result.value) }}</span>
            <button @click="toggle" :disabled="!dynamic">{{ playing ? 'Ⅱ 暂停' : '▶ 播放' }}</button>
          </h2>
          <template v-if="dynamic">
            <svg
              viewBox="0 0 1000 100"
              preserveAspectRatio="none"
              @click="
                choose(
                  Math.min(
                    23,
                    Math.max(0, Math.round(($event.offsetX / $event.currentTarget.clientWidth) * 23)),
                  ),
                )
              "
            >
              <defs>
                <linearGradient id="area" x2="0" y2="1">
                  <stop stop-color="#27cabc" stop-opacity=".4" />
                  <stop offset="1" stop-color="#27cabc" stop-opacity="0" />
                </linearGradient>
              </defs>
              <path d="M0 10H1000 M0 50H1000 M0 90H1000" stroke="#28404d" stroke-dasharray="5 4" />
              <polygon :points="'0,98 ' + line + ' 1000,98'" fill="url(#area)" />
              <polyline :points="line" fill="none" stroke="#47ded0" stroke-width="3" />
              <line
                :x1="chart[hour].x"
                :x2="chart[hour].x"
                y1="0"
                y2="98"
                stroke="#f4cd79"
                stroke-width="2"
              />
              <circle
                v-for="(p, i) in chart"
                :key="i"
                :cx="p.x"
                :cy="p.y"
                :r="hour === i ? 6 : 3"
                :fill="hour === i ? '#ffcf69' : '#a0ede4'"
              >
                <title>{{ clock(i) }} · {{ fmt(p.v) }}</title>
              </circle>
            </svg>
          </template>
          <p v-else>当前仅有静态权重，暂无分时曲线。</p>
          <input
            type="range"
            aria-label="需求小时"
            min="0"
            max="23"
            v-model.number="hour"
            :disabled="!dynamic"
            @input="pause"
          />
          <div v-if="dynamic" class="ticks">
            <button
              v-for="i in [0, 4, 8, 12, 16, 20, 23]"
              :key="i"
              :style="{ left: (i / 23) * 100 + '%' }"
              @click="choose(i)"
            >
              {{ clock(i) }}
            </button>
          </div>
        </section>
      </main>
      <aside class="charts">
        <section class="panel" v-for="isArea in [false, true]" :key="String(isArea)">
          <h2>
            {{
              isArea
                ? potential
                  ? '行政区需求排名'
                  : '行政区 POI 分布'
                : potential
                  ? '场景需求贡献'
                  : 'POI 类别构成'
            }}
          </h2>
          <small>{{
            isArea
              ? '全市各区 · 按当前' + (potential ? '场景' : '类别')
              : potential
                ? '所选区域 · 全场景占比'
                : '所选范围 · 数量与占比'
          }}</small>
          <div v-if="result" class="rows">
            <button
              v-for="(row, i) in isArea ? result.districts : result.categories"
              :key="row.key"
              :aria-pressed="row.key === (isArea ? area : potential ? scene : kind)"
              @click="pickRow(isArea, row.key)"
            >
              <span
                ><b v-if="isArea">{{ String(i + 1).padStart(2, '0') }}</b
                ><em v-else :style="{ background: color(row.key) }"></em
                >{{ isArea ? districtName(row.key) : potential ? scenes[row.key] : row.key }}</span
              >
              <strong>{{ fmt(row.value) }}</strong><small>{{
                pct(row.value, isArea ? sum(result.districts) : categoryTotal)
              }}</small>
              <i
                ><u
                  :style="{
                    background: isArea ? '#39bacb' : color(row.key),
                    width:
                      (100 * row.value) / ((isArea ? result.districts : result.categories)[0].value || 1) +
                      '%',
                  }"
                ></u
              ></i>
            </button>
          </div>
        </section>
      </aside>
    </div>
  </section>
</template>
<style scoped src="./demand-analysis.css"></style>
