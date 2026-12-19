<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch} from 'vue'
import Feature from 'ol/Feature.js'
import OlMap from 'ol/Map.js'
import View from 'ol/View.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import Point from 'ol/geom/Point.js'
import {circular} from 'ol/geom/Polygon.js'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import {fromLonLat} from 'ol/proj.js'
import {getRenderPixel} from 'ol/render.js'
import {Circle, Fill, Icon, Stroke, Style, Text} from 'ol/style.js'
import 'ol/ol.css'
import request from '../api/request'
import {getSitingSchemes} from '../api/siting'
import {groupAreas, simulate} from '../areaDemand'
import {createTiandituLayers} from '../tianditu'
import {createWuhanBoundaryLayer} from '../wuhan-boundary'
import {chargerSymbol} from '../charger-symbol'

defineProps({embedded: Boolean})
const schemes = ref([]), selected = ref(null), sites = shallowRef([])
const baseline = shallowRef(null), radius = ref(2000), capacity = ref(60)
const busy = ref(true), error = ref('')
const mode = ref('gain'), activeArea = ref(null), activeSite = shallowRef(null)
const divider = ref(50)
const page = ref(1), pageSize = ref(11)
const mapTarget = ref(null)
const rankingList = ref(null)
const lifetime = new AbortController()
const coordinateFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 1})
const format = n => coordinateFormat.format(n)
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai',
})
const baselineDate = computed(() => {
  const date = new Date(baseline.value?.date)
  return Number.isFinite(date.getTime()) ? dateFormat.format(date) : '—'
})
const valid = computed(() => radius.value >= 100 && radius.value <= 10000 &&
  capacity.value > 0 && capacity.value <= 10000)
const rows = computed(() => valid.value && sites.value.length && baseline.value
  ? simulate(baseline.value.areas, sites.value.map(site => site.coordinates), radius.value, capacity.value)
  : [])
const rowsById = computed(() => new Map(rows.value.map(row => [row.id, row])))
const total = computed(() => rows.value.reduce((sum, row) => ({
  demand: sum.demand + row.demand,
  gap: sum.gap + row.gap,
  gain: sum.gain + row.gain,
  after: sum.after + row.after,
}), {demand: 0, gap: 0, gain: 0, after: 0}))
const changePercent = row => row.gap ? format(100 * row.gain / row.gap) + '%' : '—'
const activeRow = computed(() => rowsById.value.get(activeArea.value))
const visibleRows = computed(() => rows.value.filter(row => row.gain > 0))
const pageStart = computed(() => (page.value - 1) * pageSize.value)
const pages = computed(() => Math.max(1, Math.ceil(visibleRows.value.length / pageSize.value)))
const pageRows = computed(() => visibleRows.value.slice(pageStart.value, pageStart.value + pageSize.value))

function resizeRanking() {
  const list = rankingList.value
  if (!list?.clientHeight) return
  const header = list.querySelector('.ranking-labels')
  const rowHeight = parseFloat(getComputedStyle(list).getPropertyValue('--ranking-row-height'))
  const count = Math.floor((list.clientHeight - header.offsetHeight) / rowHeight)
  const nextSize = Math.max(10, Math.min(count, 24))
  if (nextSize === pageSize.value) return
  const selectedIndex = visibleRows.value.findIndex(row => row.id === activeArea.value)
  const start = pageStart.value
  const anchor = selectedIndex >= start && selectedIndex < start + pageSize.value ? selectedIndex : start
  pageSize.value = nextSize
  page.value = Math.min(pages.value, Math.floor(anchor / nextSize) + 1)
  if (anchor === selectedIndex) nextTick(revealSelectedRow)
}

function revealSelectedRow() {
  const list = rankingList.value
  const row = list?.querySelector('[aria-pressed="true"]')
  if (!row) return
  const bounds = row.getBoundingClientRect()
  const header = list.querySelector('.ranking-labels').getBoundingClientRect()
  const bottom = list.getBoundingClientRect().bottom
  if (bounds.top < header.bottom) list.scrollTop += bounds.top - header.bottom
  else if (bounds.bottom > bottom) list.scrollTop += bounds.bottom - bottom
}

const gapScale = {
  breaks: [25, 100, 300],
  labels: ['>0–25', '>25–100', '>100–300', '>300'],
  colors: ['#fee4ac', '#f9b365', '#ed7847', '#bd3c34'],
}
const gainScale = {
  breaks: [5, 20, 50],
  labels: ['>0–5', '>5–20', '>20–50', '>50'],
  colors: ['#79e4b5', '#34c78b', '#078f66', '#005439'],
}
const legend = computed(() => mode.value === 'gain' ? gainScale : gapScale)
const areaSource = new VectorSource()
const siteSource = new VectorSource()
const radiusSource = new VectorSource()
const rankSource = new VectorSource()
const readGeoJSON = new GeoJSON()
const areaStyles = new Map()
const chargerIcon = chargerSymbol()
const selectedChargerIcon = chargerSymbol('#087735', '#ffe281')
const siteStyle = new Style({image: new Icon({src: chargerIcon, width: 15, height: 15})})
const activeSiteStyle = new Style({zIndex: 1, image: new Icon({src: selectedChargerIcon, width: 24, height: 24})})
function createAreaLayer(metric, scale) {
  return new VectorLayer({source: areaSource, style(feature) {
    const id = feature.getId()
    const row = rowsById.value.get(id)
    const active = id === activeArea.value
    if (!row || (row[metric] <= 0 && !active)) return undefined
    const value = row[metric]
    const index = scale.breaks.filter(limit => value > limit).length
    const color = scale.colors[index]
    const key = color + active + (value > 0)
    if (!areaStyles.has(key)) {
      areaStyles.set(key, new Style({
        zIndex: active ? 1 : 0,
        fill: new Fill({color: value > 0 ? color + (metric === 'gain' ? 'f0' : 'db') : '#ffffff10'}),
        stroke: new Stroke({
          color: active ? '#12372c' : metric === 'gain' ? '#0b504075' : '#f7fbfbbf',
          width: active ? 2.5 : metric === 'gain' ? 0.85 : 0.65,
        }),
      }))
    }
    return areaStyles.get(key)
  }})
}
const improvementLayer = createAreaLayer('gain', gainScale)
const beforeLayer = createAreaLayer('gap', gapScale)
const afterLayer = createAreaLayer('after', gapScale)
const thematicLayers = [improvementLayer, beforeLayer, afterLayer]
const siteLayer = new VectorLayer({
  source: siteSource,
  style: feature => feature.get('site') === activeSite.value ? activeSiteStyle : siteStyle,
})
const radiusLayer = new VectorLayer({
  source: radiusSource,
  style: new Style({
    fill: new Fill({color: '#18749220'}),
    stroke: new Stroke({color: '#163b53', width: 2, lineDash: [6, 4]}),
  }),
})
const rankLayer = new VectorLayer({
  source: rankSource,
  declutter: true,
  style(feature) {
    const active = feature.get('areaId') === activeArea.value
    const rank = feature.get('rank')
    return new Style({
      zIndex: active ? 1 : -rank,
      image: new Circle({
        radius: active ? 17 : 13,
        fill: new Fill({color: active ? '#c5ef84' : '#102e29'}),
        stroke: new Stroke({color: '#f3ffe0', width: 2}),
      }),
      text: new Text({
        text: String(rank), font: 'bold 12px system-ui',
        fill: new Fill({color: active ? '#102e29' : '#f3ffe0'}),
      }),
    })
  },
})
let map, mapResizeObserver
const rankingResizeObserver = new ResizeObserver(resizeRanking)
watch(rankingList, (list, previous) => {
  if (previous) rankingResizeObserver.unobserve(previous)
  if (list) rankingResizeObserver.observe(list)
}, {flush: 'post'})

function paintRanks() {
  rankSource.clear()
  pageRows.value.forEach((row, index) => {
    const feature = areaSource.getFeatureById(row.id)
    if (!feature) return
    // Place labels inside the widest land polygon, including clipped edge areas.
    const points = feature.getGeometry().getInteriorPoints().getCoordinates()
    const point = points.reduce((best, next) => next[2] > best[2] ? next : best)
    rankSource.addFeature(new Feature({
      geometry: new Point(point.slice(0, 2)),
      areaId: row.id,
      rank: pageStart.value + index + 1,
    }))
  })
}

function clipComparison(layer, before) {
  layer.on('prerender', event => {
    if (mode.value !== 'compare') return
    const [width, height] = event.frameState.size
    const split = width * divider.value / 100
    const left = before ? 0 : split
    const right = before ? split : width
    const corners = [[left, 0], [right, 0], [right, height], [left, height]]
      .map(pixel => getRenderPixel(event, pixel))
    event.context.save()
    event.context.beginPath()
    event.context.moveTo(...corners[0])
    corners.slice(1).forEach(point => event.context.lineTo(...point))
    event.context.closePath()
    event.context.clip()
  })
  layer.on('postrender', event => {
    if (mode.value === 'compare') event.context.restore()
  })
}
clipComparison(beforeLayer, true)
for (const layer of [afterLayer, radiusLayer, siteLayer]) clipComparison(layer, false)

function addAreas(city, areas) {
  const geometryById = new Map(city.geojson.features.map(feature =>
    [feature.properties.id, feature.geometry]))
  const features = areas.map(area => ({
    type: 'Feature',
    id: area.id,
    properties: {},
    geometry: {
      type: 'MultiPolygon',
      coordinates: area.cells.flatMap(cell => {
        const geometry = geometryById.get(cell.id)
        return geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
      }),
    },
  }))
  areaSource.clear()
  areaSource.addFeatures(readGeoJSON.readFeatures(
    {type: 'FeatureCollection', features}, {featureProjection: 'EPSG:3857'},
  ))
}

function fitCity(animate = true) {
  if (!areaSource.getFeatures().length) {
    map.getView().setCenter(fromLonLat([114.3, 30.62]))
    map.getView().setZoom(9)
    return
  }
  map.getView().fit(areaSource.getExtent(), {
    padding: [70, 35, 55, 35], duration: animate ? 240 : 0, maxZoom: 12,
  })
}

function chooseArea(id, zoom = false) {
  activeSite.value = null
  activeArea.value = id
  const index = visibleRows.value.findIndex(row => row.id === id)
  if (index >= 0) {
    page.value = Math.floor(index / pageSize.value) + 1
    nextTick(revealSelectedRow)
  }
  if (zoom) {
    const feature = areaSource.getFeatureById(id)
    if (feature) map.getView().fit(feature.getGeometry().getExtent(), {
      padding: [65, 38, 48, 38], duration: 300, maxZoom: 15,
    })
  }
}

function mapClick(event) {
  const rankedArea = map.forEachFeatureAtPixel(event.pixel, feature => feature.get('areaId'), {
    layerFilter: layer => layer === rankLayer,
  })
  if (rankedArea) {
    chooseArea(rankedArea, true)
    return
  }
  const before = mode.value === 'compare' && event.pixel[0] < map.getSize()[0] * divider.value / 100
  const site = map.forEachFeatureAtPixel(event.pixel, feature => feature.get('site'), {
    layerFilter: layer => !before && layer === siteLayer, hitTolerance: 4,
  })
  if (site) {
    activeArea.value = null
    activeSite.value = site
    return
  }
  const id = map.forEachFeatureAtPixel(event.pixel, feature => feature.getId(), {
    layerFilter: layer => layer === (mode.value === 'gain' ? improvementLayer : before ? beforeLayer : afterLayer),
  })
  chooseArea(id ?? null)
}

function showMode() {
  improvementLayer.setVisible(mode.value === 'gain')
  beforeLayer.setVisible(mode.value === 'compare')
  afterLayer.setVisible(mode.value === 'compare')
  rankLayer.setVisible(mode.value === 'gain')
}
showMode()
watch(mode, showMode)
watch([rowsById, activeArea], () => thematicLayers.forEach(layer => layer.changed()))
watch(activeArea, () => rankLayer.changed())
watch(pageRows, paintRanks)
watch(page, () => { if (rankingList.value) rankingList.value.scrollTop = 0 })
watch(divider, () => map?.render())
watch([activeSite, radius, valid], () => {
  radiusSource.clear()
  const site = activeSite.value
  if (site && valid.value) {
    radiusSource.addFeature(new Feature(circular(site.coordinates, radius.value)
      .transform('EPSG:4326', 'EPSG:3857')))
  }
  siteLayer.changed()
})
watch(rows, () => {
  const index = visibleRows.value.findIndex(row => row.id === activeArea.value)
  page.value = index < 0 ? 1 : Math.floor(index / pageSize.value) + 1
})

async function loadSites() {
  busy.value = true
  sites.value = []
  siteSource.clear()
  activeSite.value = null
  activeArea.value = null
  error.value = ''
  try {
    const {data} = await request.get('/api/v1/siting/schemes/' + selected.value, {
      timeout: 30000, signal: lifetime.signal,
    })
    if (lifetime.signal.aborted) return
    const candidates = data.selected_sites.filter(site => site.is_new_site)
    if (!candidates.length || candidates.some(site =>
      !Number.isFinite(site.longitude) || !Number.isFinite(site.latitude))) {
      throw Error('方案缺少有效的新增站点坐标，请检查方案或切换方案。')
    }
    sites.value = candidates.map(site => ({
      name: site.name,
      district: site.district,
      coordinates: [site.longitude, site.latitude],
    }))
    siteSource.addFeatures(sites.value.map(site => new Feature({
      geometry: new Point(fromLonLat(site.coordinates)), site,
    })))
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = e.message
  } finally {
    busy.value = false
  }
}

async function initialize() {
  busy.value = true
  error.value = ''
  baseline.value = null
  try {
    const [{data}, latest] = await Promise.all([
      getSitingSchemes(),
      request.get('/api/v1/supply-demand/city-jobs/latest', {signal: lifetime.signal}),
    ])
    if (lifetime.signal.aborted) return
    schemes.value = data.schemes
    if (!schemes.value.length) throw Error('暂无已保存方案，请先在充电设施选址中保存方案。')
    selected.value = schemes.value[0].scheme_id
    const task = latest.data.task_id
    if (!task) throw Error('请先在城市充电供需平衡概览中运行一次全市分析。')
    const city = await request.get('/api/v1/supply-demand/tasks/' + task, {
      params: {view: 'map'}, timeout: 60000, signal: lifetime.signal,
    })
    if (lifetime.signal.aborted) return
    const grouped = groupAreas(city.data)
    if (!grouped.areas.length) throw Error('全市结果缺少可评估网格，请重新运行全市分析。')
    baseline.value = {...grouped, date: city.data.created_at}
    capacity.value = city.data.capacity_per_station_day || 60
    addAreas(city.data, grouped.areas)
    await loadSites()
    await nextTick()
    if (!lifetime.signal.aborted) {
      map.updateSize()
      fitCity(false)
    }
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = e.message
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  const [base, labels] = createTiandituLayers()
  function updateBasemap() {
    base.setOpacity(mode.value === 'gain' ? .76 : 1)
    labels.setOpacity(mode.value === 'gain' ? .74 : 1)
  }
  watch(mode, updateBasemap)
  updateBasemap()
  map = new OlMap({
    target: mapTarget.value,
    layers: [base, ...thematicLayers, labels, createWuhanBoundaryLayer(), radiusLayer, siteLayer, rankLayer],
    view: new View({center: fromLonLat([114.3, 30.62]), zoom: 9}),
  })
  map.on('singleclick', mapClick)
  mapResizeObserver = new ResizeObserver(() => map.updateSize())
  mapResizeObserver.observe(mapTarget.value)
  initialize()
})
onBeforeUnmount(() => {
  lifetime.abort()
  mapResizeObserver?.disconnect()
  rankingResizeObserver.disconnect()
  map?.setTarget(undefined)
})
</script>

<template>
  <main class="simulation" :class="{'is-embedded': embedded}">
    <header class="simulation-header">
      <div>
        <h1>增站前后需求对比</h1>
        <p v-if="baseline">武汉全域基准 · {{baselineDate}}</p>
      </div>
      <div class="controls" role="group" aria-label="模拟参数">
        <label class="scheme-field">实施方案
          <select v-model="selected" :disabled="busy || !schemes.length" @change="loadSites">
            <option v-if="!schemes.length" :value="null">暂无可用方案</option>
            <option v-for="s in schemes" :key="s.scheme_id" :value="s.scheme_id">{{s.scheme_name}}</option>
          </select>
        </label>
        <label>直线服务半径（米）
          <input v-model.number.lazy="radius" type="number" min="100" max="10000" step="100" :disabled="busy">
        </label>
        <label>单站日容量（次）
          <input v-model.number.lazy="capacity" type="number" min="0" max="10000" step="any" :disabled="busy">
        </label>
      </div>
    </header>

    <section v-if="rows.length" class="metrics" aria-label="全市模拟结果">
      <article class="gain">
        <span>新增满足量</span>
        <div><strong>{{format(total.gain)}}</strong><small>次/天</small></div>
      </article>
      <article>
        <span>全市缺口降幅</span>
        <div><strong>{{changePercent(total)}}</strong><small>{{format(total.gap)}} → {{format(total.after)}} 次/天</small></div>
      </article>
      <article>
        <span>改善片区数量</span>
        <div><strong>{{format(visibleRows.length)}}</strong><small>个 · {{format(sites.length)}} 座新增站点</small></div>
      </article>
    </section>

    <div class="workspace">
      <section class="map-panel" aria-label="增站方案模拟地图">
        <div ref="mapTarget" class="map"></div>
        <div class="map-toolbar">
          <div class="map-modes" role="group" aria-label="地图展示指标">
            <button type="button" :aria-pressed="mode === 'gain'" @click="mode = 'gain'">改善分布</button>
            <button type="button" :aria-pressed="mode === 'compare'" @click="mode = 'compare'">实施前后对照</button>
          </div>
          <button class="map-fit" type="button" @click="chooseArea(null); fitCity()">回到全域</button>
        </div>
        <div v-if="mode === 'compare' && rows.length" class="map-compare" :style="{'--split': divider + '%'}">
          <div class="map-divider" aria-hidden="true"></div>
          <div class="compare-controls">
            <label for="simulation-divider">拖动分界线</label>
            <input id="simulation-divider" v-model.number="divider" type="range" min="0" max="100"
                   :aria-valuetext="'左侧实施前 ' + divider + '%，右侧实施后 ' + (100 - divider) + '%'">
            <span v-if="divider >= 12" class="compare-before">实施前</span>
            <span v-if="divider <= 88" class="compare-after">实施后</span>
          </div>
        </div>
        <div v-if="rows.length" class="legend">
          <h2>{{mode === 'gain' ? '缺口减少量' : '缺口量 · 前后使用同一色阶'}} <small>次/天 · 约 3 km 片区</small></h2>
          <div class="legend-scale">
            <span v-for="(label, index) in legend.labels" :key="label">
              <i :style="{background: legend.colors[index]}"></i>{{label}}
            </span>
          </div>
          <div class="legend-site"><img :src="chargerIcon" alt="" width="17" height="17">新增站点</div>
        </div>
        <div v-if="busy || error || !valid" class="map-message" :role="error || !valid ? 'alert' : 'status'">
          <template v-if="busy">正在读取方案和全市供需网格…</template>
          <template v-else-if="error">
            {{error}} <button type="button" @click="baseline ? loadSites() : initialize()">重新加载</button>
          </template>
          <template v-else>半径须为 100–10,000 米，单站日容量须大于 0 且不超过 10,000 次。</template>
        </div>
      </section>

      <aside class="details" aria-label="模拟结果详情">
        <section v-if="activeSite" class="site-detail">
          <div class="section-heading">
            <h2>{{activeSite.name || '新增站点'}}</h2>
            <button type="button" @click="activeSite = null">关闭</button>
          </div>
          <p>{{activeSite.district}} · 直线服务半径 {{format(Number(radius) || 0)}} 米</p>
        </section>

        <section v-if="activeRow" class="comparison">
          <div class="section-heading">
            <h2>片区 {{activeRow.id}}</h2>
            <button type="button" @click="chooseArea(null); fitCity()">返回全市</button>
          </div>
          <div class="change">
            <strong>{{changePercent(activeRow)}}</strong>
            <span>缺口减少 · 新增满足 {{format(activeRow.gain)}} 次/天</span>
          </div>
          <div class="comparison-row">
            <span>实施前</span><div><i :style="{width: activeRow.gap ? '100%' : '0%'}"></i></div>
            <b>{{format(activeRow.gap)}}</b>
          </div>
          <div class="comparison-row after">
            <span>实施后</span><div><i :style="{width: (activeRow.gap ? 100 * activeRow.after / activeRow.gap : 0) + '%'}"></i></div>
            <b>{{format(activeRow.after)}}</b>
          </div>
        </section>

        <section class="ranking" aria-labelledby="simulation-ranking-title">
          <div class="ranking-heading">
            <div class="section-heading">
              <h2 id="simulation-ranking-title">改善片区排名</h2>
              <span v-if="rows.length" class="ranking-count">{{format(visibleRows.length)}} 个</span>
            </div>
            <p class="ranking-caption">按需求缺口减少量排序，点击片区定位地图</p>
          </div>
          <div ref="rankingList" class="ranking-list" tabindex="0" aria-label="片区排名列表">
            <div class="ranking-labels"><span>片区</span><span>缺口减少量 <small>次/天</small></span><span>缺口降幅</span></div>
            <button v-for="(row, index) in pageRows" :key="row.id" type="button" class="area-row"
                    :aria-pressed="activeArea === row.id" @click="chooseArea(row.id, true)">
              <span class="ranked-area"><i>{{pageStart + index + 1}}</i>{{row.id}}</span>
              <b>{{format(row.gain)}}</b>
              <span class="area-change">{{changePercent(row)}}
                <span class="change-track" aria-hidden="true">
                  <i :style="{width: (row.gap ? 100 * row.gain / row.gap : 0) + '%'}"></i>
                </span>
              </span>
            </button>
            <p v-if="!pageRows.length" class="ranking-empty">{{busy ? '正在加载模拟结果…' : rows.length ? '当前参数下没有片区的缺口减少。' : '暂无可展示的模拟结果。'}}</p>
          </div>
        </section>
        <footer v-if="baseline" class="ranking-footer">
          <div v-if="visibleRows.length" class="pagination" aria-label="片区排名分页">
            <button type="button" :disabled="page === 1" @click="page--">上一页</button>
            <span aria-live="polite">{{page}} / {{pages}} 页</span>
            <button type="button" :disabled="page === pages" @click="page++">下一页</button>
          </div>
          <details class="assumptions">
            <summary>计算口径</summary>
            <p>可评估网格的公共需求为 {{rows.length ? format(total.demand) : '—'}} 次/天。排除 {{format(baseline.excluded)}} 个数据不足的陆地网格。总需求与原有站点服务量固定，新增容量按站点至网格中心的直线距离从近到远分配。模拟结果未重新计算路网通行时间。</p>
          </details>
        </footer>
      </aside>
    </div>
  </main>
</template>

<style scoped>
.simulation {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100dvh;
  min-height: 0;
  padding: 12px clamp(12px, 1.5vw, 24px) 14px;
  box-sizing: border-box;
  color: var(--workspace-text);
  background: var(--workspace-bg);
  font-size: 13px;
  color-scheme: dark;
}
.simulation * { box-sizing: border-box; }
h1, h2, p { margin: 0; }
h1 { font-size: clamp(18px, 2vw, 22px); font-weight: 700; }
h2 { font-size: 14px; }
p, small, label { color: var(--workspace-text-soft); }
p { line-height: 1.55; }
button, select, input { font: inherit; }
button, select, input[type=number] {
  background: var(--workspace-bg);
  color: var(--workspace-text);
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
}
button { padding: 6px 10px; cursor: pointer; }
button:hover:not(:disabled) { border-color: var(--workspace-accent); }
button:disabled { opacity: .45; cursor: default; }
:focus-visible { outline: 2px solid var(--workspace-accent); outline-offset: 2px; }
.simulation-header {
  display: grid;
  grid-template-columns: minmax(max-content, 1fr) minmax(0, 640px);
  align-items: end;
  gap: 18px;
}
.simulation-header p { margin-top: 4px; }
.controls { display: grid; grid-template-columns: minmax(0, 1fr) repeat(2, minmax(132px, .5fr)); gap: 10px; }
.controls label { display: grid; gap: 5px; min-width: 0; font-size: 13px; }
.controls select, .controls input { width: 100%; min-width: 0; height: 36px; padding: 5px 10px; font-size: 14px; }
.controls select { text-overflow: ellipsis; }

.metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.metrics article {
  min-width: 0;
  display: grid;
  align-content: center;
  gap: 4px;
  padding: 9px 13px;
  border-radius: 8px;
  border: 1px solid var(--workspace-line);
  background: var(--workspace-surface);
}
.metrics span { color: var(--workspace-text-soft); font-size: 14px; }
.metrics article > div { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 8px; }
.metrics strong { font-size: 30px; line-height: 1.12; }
.metrics small { font-size: 12px; }
.metrics .gain { background: #102e32; border-color: #266168; }
.gain strong, .change strong, .area-row b { color: #6de0bf; }
.metrics strong, .change strong, .comparison-row b, .area-row { font-variant-numeric: tabular-nums; }

.workspace {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) max(280px, 23%);
  gap: 12px;
}
.map-panel, .details {
  min-height: 0;
  border: 1px solid var(--workspace-line);
  border-radius: 8px;
}
.map-panel { position: relative; overflow: hidden; background: #e9eeea; }
.map { position: absolute; inset: 0; }
.map-toolbar {
  position: absolute;
  top: 12px;
  left: 12px;
  right: 12px;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  pointer-events: none;
}
.map-modes, .map-fit, .legend, .map-message {
  pointer-events: auto;
  color: #eaf5f9;
  background: #101f2e;
  border: 1px solid #2c4352;
  border-radius: 8px;
  box-shadow: 0 3px 12px #03152442;
}
.map-modes { display: flex; flex-wrap: wrap; padding: 3px; gap: 2px; }
.map-modes button, .map-fit { min-height: 34px; padding: 5px 11px; font-size: 13px; font-weight: 600; border-radius: 6px; }
.map-modes button { background: transparent; border-color: transparent; }
.map-modes button[aria-pressed=true] { color: #a3f6e6; background: #23525b; }
.map-fit { white-space: nowrap; }
.map-panel :deep(.ol-zoom) { top: auto; left: auto; right: 12px; bottom: 35px; background: #101f2e; }
.map-panel :deep(.ol-zoom button) { width: 28px; height: 28px; background: #172d3d; color: #eaf5f9; }
.map-panel :deep(.ol-zoom button:hover) { background: #23525b; }
.map-toolbar { z-index: 2; }
.map-compare { position: absolute; inset: 0; pointer-events: none; }
.map-divider {
  position: absolute;
  inset: 0 auto 0 var(--split);
  width: 2px;
  transform: translateX(-50%);
  background: #fff;
  box-shadow: 0 0 0 1px #173747b3;
}
.compare-controls { position: absolute; inset: 55px 0 auto; display: grid; justify-items: center; }
.compare-controls label, .compare-before, .compare-after {
  padding: 4px 8px;
  border-radius: 4px;
  background: #101f2e;
  color: #eaf5f9;
  font-size: 12px;
}
.compare-controls input {
  width: 100%;
  height: 22px;
  margin: 0;
  padding: 0;
  pointer-events: auto;
  cursor: ew-resize;
  accent-color: #2bb9a1;
}
.compare-before, .compare-after { position: absolute; bottom: 0; }
.compare-before { left: 12px; }
.compare-after { right: 12px; }
.legend { position: absolute; bottom: 28px; left: 12px; padding: 8px 10px; max-width: calc(100% - 62px); }
.legend h2 { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; font-size: 13px; }
.legend h2 small { font-weight: 400; }
.legend-scale { display: flex; flex-wrap: wrap; gap: 5px 10px; margin: 6px 0; font-size: 12px; }
.legend-scale span { display: inline-flex; gap: 4px; align-items: center; }
.legend-scale i { width: 12px; height: 10px; border-radius: 2px; }
.legend-site { display: flex; gap: 7px; align-items: center; font-size: 12px; }
.legend-site img { flex: none; }
.map-message {
  position: absolute;
  top: 47%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: max-content;
  max-width: 86%;
  padding: 14px;
}
.map-message button { margin: 4px 0 0 4px; }

.details { min-width: 0; overflow: hidden; display: flex; flex-direction: column; background: var(--workspace-surface); }
.site-detail, .comparison { flex: none; padding: 10px 12px; border-bottom: 1px solid var(--workspace-line); }
.site-detail h2 { overflow-wrap: anywhere; }
.section-heading, .change, .pagination { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.site-detail { background: #122c38; }
.site-detail p { margin-top: 7px; }
.change { justify-content: flex-start; align-items: baseline; margin: 4px 0 6px; }
.change strong { font-size: 22px; }
.change span { color: var(--workspace-text-soft); font-size: 12px; }
.comparison-row {
  display: grid;
  align-items: center;
  grid-template-columns: 3em minmax(0, 1fr) 6em;
  gap: 8px;
  margin: 7px 0;
  font-size: 12px;
}
.comparison-row div { height: 7px; background: var(--workspace-bg); border-radius: 9px; overflow: hidden; }
.comparison-row i { display: block; height: 100%; border-radius: inherit; background: #e8996a; }
.comparison-row.after i { background: #46c7aa; }
.comparison-row b { text-align: right; }
.ranking { display: flex; flex: 1; flex-direction: column; min-height: 0; }
.ranking-heading { flex: none; padding: 12px 12px 8px; }
.ranking-heading h2 { font-size: 18px; font-weight: 700; }
.ranking-count { color: var(--workspace-text-soft); font-size: 13px; white-space: nowrap; }
.ranking-caption { margin-top: 4px; font-size: 12px; }
.ranking-list {
  --ranking-row-height: 46px;
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-gutter: stable;
}
.ranking-list:focus-visible { outline-offset: -2px; }
.ranking-labels, .area-row {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, .75fr);
  gap: 5px;
  align-items: center;
  text-align: right;
  padding: 6px 12px;
}
.ranking-labels {
  position: sticky;
  z-index: 1;
  top: 0;
  background: #142837;
  border-block: 1px solid var(--workspace-line);
  font-size: 13px;
  color: var(--workspace-text-soft);
}
.ranking-labels small { display: block; font-size: 11px; }
.area-row {
  width: 100%;
  min-height: var(--ranking-row-height);
  font-size: 14px;
  border-color: transparent;
  border-bottom-color: var(--workspace-line);
  border-radius: 0;
  background: transparent;
}
.area-row b { font-size: 16px; }
.area-row:hover:not(:disabled) { background: #142d3a; border-color: transparent; border-bottom-color: var(--workspace-line); }
.area-row:focus-visible { outline-offset: -2px; }
.ranking-labels span:first-child, .area-row span:first-child { text-align: left; }
.area-row[aria-pressed=true] { border-color: #44897f; background: #173c40; border-radius: 5px; }
.ranked-area { display: inline-flex; align-items: center; gap: 5px; }
.ranked-area i {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  flex: none;
  padding-inline: 3px;
  border-radius: 50%;
  background: #25493d;
  color: #e6fae0;
  font: 650 10px system-ui;
}
.area-row[aria-pressed=true] .ranked-area i { background: #c5ef84; color: #102e29; }
.area-change { display: grid; justify-items: end; gap: 3px; }
.change-track { width: min(100%, 60px); height: 3px; overflow: hidden; border-radius: 3px; background: #2a424f; }
.change-track i { display: block; height: 100%; background: #64bfaa; }
.ranking-empty { padding: 12px; }
.ranking-footer { flex: none; border-top: 1px solid var(--workspace-line); }
.pagination { justify-content: flex-start; padding: 7px 10px; font-size: 12px; color: var(--workspace-text-soft); }
.pagination span { white-space: nowrap; }
.pagination button { white-space: nowrap; }
.assumptions { padding: 0 12px; border-top: 1px solid var(--workspace-line); }
.assumptions summary { padding: 9px 0; cursor: pointer; color: var(--workspace-text-soft); }
.assumptions p { max-height: 90px; overflow: auto; margin-bottom: 8px; font-size: 12px; }
.is-embedded .ranking-footer { padding-right: 76px; }
.is-embedded .assumptions { min-height: 35px; }

@media (max-width: 860px), (max-height: 620px) {
  .simulation { overflow-y: auto; }
  .workspace { flex: 1 0 440px; }
  .ranking-list { --ranking-row-height: 42px; }
}
@media (max-width: 720px) {
  .simulation-header, .workspace { grid-template-columns: 1fr; }
  .workspace { flex: none; }
  .simulation-header { gap: 9px; }
  .map-panel { min-height: 320px; height: 56dvh; }
  .details { height: clamp(380px, 68dvh, 650px); }
  .metrics article { padding-inline: 8px; }
  .metrics strong { font-size: clamp(21px, 5vw, 30px); }
  .metrics span { font-size: 13px; }
}
@media (max-width: 460px) {
  .controls { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .scheme-field { grid-column: 1 / -1; }
}
</style>
