<template>
  <div class="comparison-dashboard">
    <header class="dashboard-header">
      <div class="header-title">
        <span>武汉市智慧充电设施规划决策驾驶舱</span>
        <strong>多方案比选分析</strong>
      </div>

      <div class="header-schemes">
        <div class="scheme-chip scheme-chip-a">
          <span>方案A · {{ schemeA ? modelDisplayName(schemeA.model_type) : '待选择模型' }}</span>
          <strong>{{ schemeA ? decisionSummary(schemeA).positioning : '请选择已保存方案' }}</strong>
          <em>{{ schemeA ? schemeA.scheme_name : '选择一个历史方案进行对比' }}</em>
        </div>
        <div class="scheme-vs">VS</div>
        <div class="scheme-chip scheme-chip-b">
          <span>方案B · {{ schemeB ? modelDisplayName(schemeB.model_type) : '待选择模型' }}</span>
          <strong>{{ schemeB ? decisionSummary(schemeB).positioning : '请选择已保存方案' }}</strong>
          <em>{{ schemeB ? schemeB.scheme_name : '选择一个历史方案进行对比' }}</em>
        </div>
      </div>

      <div class="header-recommendation">
        <span>智能决策建议</span>
        <strong>{{ hasRecommendation ? recommendedLabel : '等待比选结果' }}</strong>
      </div>
    </header>

    <main class="dashboard-body">
      <aside class="left-panel">
        <section class="panel">
          <div class="panel-head">
            <div>
              <span>方案库与综合评价</span>
              <strong>历史已保存方案</strong>
            </div>
            <em>{{ schemes.length }} 个</em>
          </div>

          <div v-if="schemes.length" class="scheme-toolbar">
            <button type="button" class="toolbar-btn" @click="toggleManageMode">
              {{ manageMode ? '完成管理' : '批量管理' }}
            </button>
            <template v-if="manageMode">
              <button type="button" class="toolbar-btn" @click="toggleSelectAllDelete">
                {{ allSchemesSelectedForDelete ? '取消全选' : '全选' }}
              </button>
              <button
                type="button"
                class="toolbar-btn danger"
                :disabled="!deleteSelectionIds.length || deletingBatch"
                @click="removeSelectedSchemes"
              >
                {{ deletingBatch ? '删除中' : `批量删除(${deleteSelectionIds.length})` }}
              </button>
            </template>
          </div>

          <div v-if="loadingSchemes" class="empty-state">正在加载已保存方案...</div>
          <div v-else-if="!schemes.length" class="empty-state">
            当前还没有可比选的已保存方案。请先在“智能选址规划”中运行并保存单个方案。
          </div>
          <div v-else class="scheme-list">
            <label
              v-for="item in schemes"
              :key="item.scheme_id"
              :class="['scheme-option', selectedIds.includes(item.scheme_id) ? 'active' : '']"
            >
              <input
                v-if="manageMode"
                type="checkbox"
                class="delete-select-checkbox"
                :checked="deleteSelectionIds.includes(item.scheme_id)"
                @click.stop
                @change="toggleDeleteSelection(item.scheme_id)"
              />
              <input
                type="checkbox"
                :checked="selectedIds.includes(item.scheme_id)"
                @change="toggleScheme(item.scheme_id)"
              />
              <div class="scheme-option-copy">
                <strong>{{ item.scheme_name }}</strong>
                <span>{{ modelDisplayName(item.model_type) }}</span>
                <div class="decision-summary">
                  <div class="decision-summary-head">
                    <span>{{ decisionSummary(item).positioning }}</span>
                    <b>{{ decisionSummary(item).recommendationLevel }}</b>
                  </div>
                  <small v-if="decisionSummary(item).advantages.length" class="decision-advantage">
                    优势：{{ decisionSummary(item).advantages.join('；') }}
                  </small>
                  <small v-if="decisionSummary(item).disadvantages.length" class="decision-disadvantage">
                    不足：{{ decisionSummary(item).disadvantages.join('；') }}
                  </small>
                </div>
              </div>
              <div class="scheme-score">
                <b :title="schemeScoreTitle(item)">{{ formatSchemeScore(item) }}</b>
                <small>分</small>
              </div>
            </label>
          </div>
        </section>

      </aside>

      <section class="center-panel">
        <div class="map-grid">
          <div ref="mapCompareRef" class="map-compare" :style="{ '--map-split': `${mapSplit}%` }">
            <article class="map-panel map-panel-a" :style="{ width: `${mapSplit}%` }">
              <div class="map-panel-head">
                <div>
                  <span>方案A空间布局</span>
                  <strong>{{ schemeA ? schemeA.scheme_name : '未选择方案A' }}</strong>
                </div>
                <em>{{ schemeA ? modelDisplayName(schemeA.model_type) : '' }}</em>
              </div>
              <div ref="mapARef" class="map-box"></div>
            </article>

            <article class="map-panel map-panel-b" :style="{ left: `${mapSplit}%`, width: `calc(100% - ${mapSplit}%)` }">
              <div class="map-panel-head">
                <div>
                  <span>方案B空间布局</span>
                  <strong>{{ schemeB ? schemeB.scheme_name : '未选择方案B' }}</strong>
                </div>
                <em>{{ schemeB ? modelDisplayName(schemeB.model_type) : '' }}</em>
              </div>
              <div ref="mapBRef" class="map-box"></div>
            </article>

            <div class="map-floating-legend map-floating-legend-a">
              <strong>方案A图例</strong>
              <span class="legend-item"><i class="legend-dot site-a"></i>推荐站点</span>
              <span class="legend-item"><i class="legend-dot demand"></i>需求点</span>
              <span class="legend-item"><i class="legend-ring"></i>服务范围</span>
            </div>

            <div class="map-floating-legend map-floating-legend-b">
              <strong>方案B图例</strong>
              <span class="legend-item"><i class="legend-dot site-b"></i>推荐站点</span>
              <span class="legend-item"><i class="legend-dot demand"></i>需求点</span>
              <span class="legend-item"><i class="legend-ring"></i>服务范围</span>
            </div>

            <div
              class="map-divider"
              :style="{ left: `${mapSplit}%` }"
              title="左右调整地图比例"
              @pointerdown.prevent="startMapSplitDrag"
            >
              <button type="button" aria-label="调整地图比例">‹›</button>
            </div>
          </div>
        </div>

      </section>

      <aside class="right-panel">
        <section class="panel">
          <div class="panel-head">
            <div>
              <span>综合决策分析</span>
              <strong>核心指标对比</strong>
            </div>
          </div>

          <div class="metric-card" title="覆盖率越高，方案覆盖的需求点比例越大">
            <div class="metric-title">空间覆盖能力</div>
            <div class="metric-rows">
              <div class="metric-row">
                <span>方案A</span>
                <div class="progress-track"><i class="bar-a" :style="{ width: `${metricRatio(resultA?.summary.coverage) * 100}%` }"></i></div>
                <strong>{{ formatPercent(resultA?.summary.coverage) }}</strong>
              </div>
              <div class="metric-row">
                <span>方案B</span>
                <div class="progress-track"><i class="bar-b" :style="{ width: `${metricRatio(resultB?.summary.coverage) * 100}%` }"></i></div>
                <strong>{{ formatPercent(resultB?.summary.coverage) }}</strong>
              </div>
            </div>
          </div>

          <div class="metric-card" title="平均服务距离越短，需求点获得服务的空间效率越高">
            <div class="metric-title">服务效率 / 平均距离</div>
            <div class="metric-values">
              <div>
                <span>方案A</span>
                <strong>{{ formatDistance(resultA?.summary.distance) }}</strong>
              </div>
              <div>
                <span>方案B</span>
                <strong>{{ formatDistance(resultB?.summary.distance) }}</strong>
              </div>
            </div>
          </div>

          <div class="metric-card" title="公平指数用于观察不同区域的服务负载差异">
            <div class="metric-title">空间均衡 / 公平指数</div>
            <div class="metric-rows">
              <div class="metric-row">
                <span>方案A</span>
                <div class="progress-track"><i class="bar-a" :style="{ width: `${metricRatio(resultA?.summary.balance) * 100}%` }"></i></div>
                <strong>{{ formatPercent(resultA?.summary.balance) }}</strong>
              </div>
              <div class="metric-row">
                <span>方案B</span>
                <div class="progress-track"><i class="bar-b" :style="{ width: `${metricRatio(resultB?.summary.balance) * 100}%` }"></i></div>
                <strong>{{ formatPercent(resultB?.summary.balance) }}</strong>
              </div>
            </div>
          </div>

          <div class="metric-card" title="投资成本越低，建设投入压力越小">
            <div class="metric-title">投资成本</div>
            <div class="metric-values">
              <div>
                <span>方案A</span>
                <strong>{{ formatCost(resultA?.summary.cost) }}</strong>
              </div>
              <div>
                <span>方案B</span>
                <strong>{{ formatCost(resultB?.summary.cost) }}</strong>
              </div>
            </div>
          </div>
        </section>

        <section class="panel planning-effect-panel">
          <div class="panel-head">
            <div>
              <span>规划实施成效</span>
              <strong>规划效果评价</strong>
            </div>
          </div>

          <div class="effect-columns effect-columns-head">
            <span>指标</span>
            <b>方案A</b>
            <b>方案B</b>
          </div>

          <div class="effect-group">
            <h4>服务覆盖效果</h4>
            <div class="effect-row">
              <span>覆盖需求点</span>
              <strong>{{ formatCount(resultA?.summary.coveredDemandPoints) }}</strong>
              <strong>{{ formatCount(resultB?.summary.coveredDemandPoints) }}</strong>
            </div>
            <div class="effect-row">
              <span>覆盖住宅类 POI</span>
              <strong>{{ formatCount(resultA?.summary.coveredResidentialCount) }}</strong>
              <strong>{{ formatCount(resultB?.summary.coveredResidentialCount) }}</strong>
            </div>
            <div class="effect-row">
              <span>覆盖商业类 POI</span>
              <strong>{{ formatCount(resultA?.summary.coveredCommercialCount) }}</strong>
              <strong>{{ formatCount(resultB?.summary.coveredCommercialCount) }}</strong>
            </div>
            <div class="effect-row">
              <span>覆盖医疗类 POI</span>
              <strong>{{ formatCount(resultA?.summary.coveredHospitalCount) }}</strong>
              <strong>{{ formatCount(resultB?.summary.coveredHospitalCount) }}</strong>
            </div>
            <p class="effect-note">按需求点 POI 类型统计，接口未提供类型时显示 --。</p>
          </div>

          <div class="effect-group">
            <h4>服务效率</h4>
            <div class="effect-row">
              <span>平均驾车时间</span>
              <strong>{{ formatMinutes(resultA?.summary.averageTravelTime) }}</strong>
              <strong>{{ formatMinutes(resultB?.summary.averageTravelTime) }}</strong>
            </div>
            <div class="effect-row">
              <span>15分钟可达覆盖率</span>
              <strong>{{ formatPercent(resultA?.summary.fifteenMinuteCoverage) }}</strong>
              <strong>{{ formatPercent(resultB?.summary.fifteenMinuteCoverage) }}</strong>
            </div>
            <div class="effect-row">
              <span>最大服务时间</span>
              <strong>{{ formatMinutes(resultA?.summary.maximumTravelTime) }}</strong>
              <strong>{{ formatMinutes(resultB?.summary.maximumTravelTime) }}</strong>
            </div>
            <p class="effect-note">基于道路可达性评价充电设施服务效率。</p>
          </div>
        </section>

        <section class="panel radar-panel radar-panel-right">
          <div class="panel-head">
            <div>
              <span>综合评价</span>
              <strong>方案雷达图</strong>
            </div>
          </div>
          <div ref="radarRightRef" class="chart-box"></div>
        </section>

        <section class="panel decision-panel">
          <div class="panel-head">
            <div>
              <span>综合决策分析</span>
              <strong>智能决策建议</strong>
            </div>
          </div>
          <div class="decision-recommendation">
            {{ recommendationDetails.title }}
          </div>
          <div class="recommendation-reasons">
            <div v-for="(reason, index) in recommendationDetails.reasons" :key="`${reason}-${index}`" class="recommendation-reason">
              <i>{{ index + 1 }}</i>
              <span>{{ reason }}</span>
            </div>
          </div>
          <p class="decision-note">建议结合建设时序、用地条件和财政预算进行最终研判。</p>
        </section>

      </aside>

      <section class="panel chart-panel bottom-analysis-panel">
        <div class="panel-head">
          <div>
            <span>分析图表</span>
            <strong>方案效益分析</strong>
          </div>
          <div class="tab-group">
            <button
              v-for="tab in tabs"
              :key="tab.key"
              type="button"
              :class="{ active: activeTab === tab.key }"
              @click="activeTab = tab.key"
            >
              {{ tab.label }}
            </button>
          </div>
        </div>
        <div v-if="activeTab === 'summary'" class="summary-pane">
          {{ summaryText }}
        </div>
        <div v-else ref="chartRef" class="chart-box chart-box-large"></div>
      </section>
    </main>

    <div v-if="pageError" class="floating-error">{{ pageError }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import Feature from '@supermapgis/iclient-ol/node_modules/ol/Feature.js'
import GeoJSON from '@supermapgis/iclient-ol/node_modules/ol/format/GeoJSON.js'
import Point from '@supermapgis/iclient-ol/node_modules/ol/geom/Point.js'
import Map from '@supermapgis/iclient-ol/node_modules/ol/Map.js'
import TileLayer from '@supermapgis/iclient-ol/node_modules/ol/layer/Tile.js'
import VectorLayer from '@supermapgis/iclient-ol/node_modules/ol/layer/Vector.js'
import VectorSource from '@supermapgis/iclient-ol/node_modules/ol/source/Vector.js'
import View from '@supermapgis/iclient-ol/node_modules/ol/View.js'
import { Tianditu } from '@supermapgis/iclient-ol/mapping/Tianditu.js'
import { transform } from '@supermapgis/iclient-ol/node_modules/ol/proj.js'
import { Circle as CircleStyle, Fill, Icon, Stroke, Style } from '@supermapgis/iclient-ol/node_modules/ol/style.js'

import { compareSitingSchemes, deleteSitingScheme, getSitingSchemeAnalysis, getSitingSchemes } from '../api/siting'

type ComparisonTab = 'coverage' | 'efficiency' | 'balance' | 'cost' | 'summary'

interface SchemeItem {
  scheme_id: number
  scheme_name: string
  model_type: string
  site_count: number
  coverage_rate: number
  average_distance: number
  maximum_distance: number
  total_cost: number
  fairness_index: number | null
  created_at?: string
  compareScore?: number | null
  decision_summary?: {
    recommendationLevel?: string
    positioning?: string
    advantages?: string[]
    disadvantages?: string[]
  }
}

interface CompareMeta {
  method: string
  weights: Record<string, number>
  consistencyRatio: number | null
  consistencyPassed: boolean
  bestSchemeId: number | null
}

interface ResultSummary {
  coverage: number
  distance: number
  maxDistance: number
  balance: number | null
  cost: number
  siteCount: number
  totalDemandPoints: number
  coveredDemandPoints: number
  coveredDemandText: string
  averageTravelTime: number | null
  maximumTravelTime: number | null
  fifteenMinuteCoverage: number | null
  coveredResidentialCount: number | null
  coveredCommercialCount: number | null
  coveredHospitalCount: number | null
  maxLoad: number
  avgLoad: number
}

interface SolutionResult {
  id: number
  name: string
  modelType: string
  summary: ResultSummary
  topSites: Array<Record<string, any>>
  map_result: {
    selected_sites: any
    demand_points: any
    service_areas: any
    assignment_lines: any
  }
}

interface MapTheme {
  primary: string
  areaFill: string
  areaStroke: string
}

interface MapContext {
  map: Map
  serviceLayer: VectorLayer<any>
  demandLayer: VectorLayer<any>
  lineLayer: VectorLayer<any>
  siteLayer: VectorLayer<any>
  hoverLayer: VectorLayer<any>
}

const MAP_PROJECTION = 'EPSG:3857'
const DATA_PROJECTION = 'EPSG:4326'
const query = new URLSearchParams(window.location.search)
const TIANDITU_KEY = query.get('tdt') || import.meta.env.VITE_TIANDITU_KEY || 'e8180456508075796e0aacfd2517137c'
const geojson = new GeoJSON()
const tabs = [
  { key: 'coverage', label: '覆盖能力分析' },
  { key: 'efficiency', label: '服务效率分析' },
  { key: 'balance', label: '空间均衡分析' },
  { key: 'cost', label: '投资成本分析' },
  { key: 'summary', label: '方案总结' },
] as const

const modelNameMap: Record<string, string> = {
  p_median: 'P-median 距离优化模型',
  mclp: 'MCLP 覆盖优化模型',
  k_center: 'K-center 均衡布局模型',
  kmeans: 'K-means 聚类布局模型',
}

const themeA: MapTheme = {
  primary: '#2563EB',
  areaFill: 'rgba(59, 130, 246, 0.12)',
  areaStroke: 'rgba(96, 165, 250, 0.85)',
}

const themeB: MapTheme = {
  primary: '#16A34A',
  areaFill: 'rgba(34, 197, 94, 0.12)',
  areaStroke: 'rgba(34, 197, 94, 0.8)',
}

const mapARef = ref<HTMLElement | null>(null)
const mapBRef = ref<HTMLElement | null>(null)
const mapCompareRef = ref<HTMLElement | null>(null)
const radarRightRef = ref<HTMLElement | null>(null)
const chartRef = ref<HTMLElement | null>(null)

const loadingSchemes = ref(false)
const deletingBatch = ref(false)
const pageError = ref('')
const activeTab = ref<ComparisonTab>('coverage')
const mapSplit = ref(50)
const schemes = ref<SchemeItem[]>([])
const selectedIds = ref<number[]>([])
const manageMode = ref(false)
const deleteSelectionIds = ref<number[]>([])
const resultMap = reactive<Record<number, SolutionResult>>({})
const compareMetrics = reactive<Record<number, {
  coverage: number
  distance: number
  cost: number
  costScore?: number
}>>({})
const compareMeta = ref<CompareMeta>({
  method: 'AHP',
  weights: {},
  consistencyRatio: null,
  consistencyPassed: true,
  bestSchemeId: null,
})

let mapAContext: MapContext | null = null
let mapBContext: MapContext | null = null
let syncingView = false
let echartsModule: any = null
let radarChart: any = null
let radarHost: HTMLElement | null = null
let bottomChart: any = null
let bottomChartHost: HTMLElement | null = null

const selectedSchemes = computed(() =>
  selectedIds.value
    .map((id) => schemes.value.find((item) => item.scheme_id === id))
    .filter(Boolean) as SchemeItem[],
)

const schemeA = computed(() => selectedSchemes.value[0] ?? null)
const schemeB = computed(() => selectedSchemes.value[1] ?? null)
const resultA = computed(() => (schemeA.value ? resultMap[schemeA.value.scheme_id] : null))
const resultB = computed(() => (schemeB.value ? resultMap[schemeB.value.scheme_id] : null))
const allSchemesSelectedForDelete = computed(
  () => schemes.value.length > 0 && deleteSelectionIds.value.length === schemes.value.length,
)

const topSites = computed(() => {
  const source = resultA.value ?? resultB.value
  if (!source) return []
  return source.topSites.slice(0, 10).map((site, index) => ({
    key: `${site.site_id ?? index}-${site.name ?? 'site'}`,
    name: site.name || `推荐站点 ${index + 1}`,
    district: site.district,
    coverageCount: site.covered_demand_count ?? site.service_count ?? site.assigned_demand ?? 0,
  }))
})

const recommendedLabel = computed(() => {
  const best = getBestScheme()
  return best ? best.scheme_name : '待选择'
})

const hasRecommendation = computed(() => Boolean(getBestScheme()))



const recommendationDetails = computed(() => {
  const winner = getBestScheme()
  if (!winner) {
    return {
      title: '等待选择方案',
      score: '--',
      reasons: ['请从左侧历史方案库中选择两个已保存方案。'],
    }
  }

  const loser = selectedSchemes.value.find((item) => item.scheme_id !== winner.scheme_id)
  const winnerMetrics = displaySchemeMetrics(winner)
  const loserMetrics = loser ? displaySchemeMetrics(loser) : null
  const reasons: string[] = []

  if (loserMetrics) {
    const coverageDelta = Math.abs(metricRatio(winnerMetrics.coverage) - metricRatio(loserMetrics.coverage)) * 100
    const distanceDelta = Math.abs(Number(winnerMetrics.distance || 0) - Number(loserMetrics.distance || 0))
    const costDelta = Math.abs(Number(winnerMetrics.cost || 0) - Number(loserMetrics.cost || 0))

    if (metricRatio(winnerMetrics.coverage) >= metricRatio(loserMetrics.coverage) && coverageDelta > 0.1) {
      reasons.push(`覆盖能力较另一方案提升 ${coverageDelta.toFixed(1)}%`)
    }
    if (Number(winnerMetrics.distance || 0) <= Number(loserMetrics.distance || 0) && distanceDelta > 1) {
      reasons.push(`平均服务距离缩短 ${Math.round(distanceDelta).toLocaleString('zh-CN')} m`)
    }
    if (Number(winnerMetrics.cost || 0) <= Number(loserMetrics.cost || 0) && costDelta > 0) {
      reasons.push(`投资规模减少 ${formatCost(costDelta)}`)
    }
    if (metricRatio(winner.fairness_index) >= metricRatio(loser.fairness_index) + 0.01) {
      reasons.push('空间服务负载更加均衡')
    }
  }

  if (!reasons.length) {
    reasons.push('综合指标表现更优，适合作为当前优先研判方案')
  }

  return {
    title: `推荐${winner.scheme_name}`,
    score: `${formatSchemeScore(winner)} 分`,
    reasons: reasons.slice(0, 3),
  }
})

const summaryText = computed(() => {
  if (!schemeA.value || !schemeB.value || !resultA.value || !resultB.value) {
    return '请从左侧历史方案库中选择两个已保存单方案，系统会自动调取当时的分析结果并生成比选结论。'
  }

  const winner = getBestScheme()
  if (!winner) {
    return '两个方案的地图和指标已加载，可继续查看覆盖、效率、均衡与投资四类对比图表。'
  }

  const loser = winner.scheme_id === schemeA.value.scheme_id ? schemeB.value : schemeA.value
  const consistencyText =
    compareMeta.value.consistencyRatio == null
      ? ''
      : `，一致性比率 CR=${compareMeta.value.consistencyRatio.toFixed(4)}${compareMeta.value.consistencyPassed ? '，通过一致性检验' : '，未通过一致性检验'}`
  return `${winner.scheme_name} 在 ${compareMeta.value.method} 综合评分上优于 ${loser?.scheme_name || '另一方案'}。当前更适合作为优先推进方案，建议重点关注其覆盖率、平均服务距离与投资成本之间的综合平衡${consistencyText}。`
})

function modelDisplayName(modelType?: string) {
  return modelNameMap[modelType || ''] || modelType || '--'
}

function firstFiniteNumber(...values: any[]): number | null {
  for (const value of values) {
    const numeric = Number(value)
    if (value !== null && value !== undefined && value !== '' && Number.isFinite(numeric)) {
      return numeric
    }
  }
  return null
}

function formatPercent(value?: number | null) {
  if (value === null || value === undefined || value === '') return '暂无评价'
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return numeric <= 1 ? `${(numeric * 100).toFixed(1)}%` : `${numeric.toFixed(1)}%`
}

function formatDistance(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return `${numeric.toFixed(0)} m`
}

function formatMinutes(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return `${numeric.toFixed(0)} min`
}

function formatCount(value?: number | null) {
  if (value === null || value === undefined || value === '') return '--'
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return `${numeric.toLocaleString('zh-CN')} 个`
}

function formatCost(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return numeric >= 10000 ? `${(numeric / 10000).toFixed(1)} 万元` : `${numeric.toFixed(0)} 元`
}

function metricRatio(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return 0
  if (numeric <= 1) return Math.max(0, Math.min(1, numeric))
  return Math.max(0, Math.min(1, numeric / 100))
}

function formatScore(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '--'
  return numeric.toFixed(1)
}

function inverseMetricScore(value?: number | null, reference = 1) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric) || reference <= 0) return 0
  return Math.max(0, Math.min(100, (1 - numeric / reference) * 100))
}

// Keep the backend score as the decision basis, and use a monotonic display
// transform so a low raw score is easier to read without changing ranking.
const DISPLAY_SCORE_BASE = 60
const DISPLAY_SCORE_WEIGHT = 0.4

function rawSchemeScore(item: SchemeItem) {
  if (item.compareScore != null && Number.isFinite(Number(item.compareScore))) {
    return Number(item.compareScore)
  }
  const fallback = Number(buildSchemeFallbackScore(item))
  return Number.isFinite(fallback) ? fallback : null
}

function presentationScore(value?: number | null) {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return null
  return Math.max(0, Math.min(100, DISPLAY_SCORE_BASE + numeric * DISPLAY_SCORE_WEIGHT))
}

function formatSchemeScore(item: SchemeItem) {
  return formatScore(presentationScore(rawSchemeScore(item)))
}

function schemeScoreTitle(item: SchemeItem) {
  const raw = rawSchemeScore(item)
  if (raw == null) return '等待动态综合评分'
  return `展示分 ${formatScore(presentationScore(raw))}；真实综合决策分 ${formatScore(raw)}`
}

function buildSchemeFallbackScore(item: SchemeItem) {
  const displayMetrics = displaySchemeMetrics(item)
  const coverageScore = Math.max(0, Math.min(100, Number(displayMetrics.coverage || 0) / 0.4 * 100))
  const serviceEfficiencyScore = Math.max(0, Math.min(100, (1 - Number(displayMetrics.distance || 0) / 5000) * 100))
  const balanceScore = metricRatio(item.fairness_index) * 100
  const costScore = Math.max(0, Math.min(100, (1 - Number(displayMetrics.cost || 0) / 80000000) * 100))

  const weights = compareMeta.value.weights
  const coverageWeight = Number(weights.coverage ?? 0.4668)
  const efficiencyWeight = Number(weights.service_efficiency ?? 0.2771)
  const balanceWeight = Number(weights.spatial_balance ?? 0.1601)
  const costWeight = Number(weights.cost ?? 0.096)

  return (
    coverageScore * coverageWeight +
    serviceEfficiencyScore * efficiencyWeight +
    balanceScore * balanceWeight +
    costScore * costWeight
  )
}

function emptyFeatureCollection() {
  return { type: 'FeatureCollection', features: [] as any[] }
}

function normalizeFeatureCollection(input: any) {
  if (!input) return emptyFeatureCollection()
  if (input.type === 'FeatureCollection' && Array.isArray(input.features)) return input
  if (Array.isArray(input.features)) return { type: 'FeatureCollection', features: input.features }
  if (Array.isArray(input)) return { type: 'FeatureCollection', features: input }
  return emptyFeatureCollection()
}

function classifyDemandPoi(properties: Record<string, any>) {
  const text = [
    properties.poi_type,
    properties.poiType,
    properties.type,
    properties.category,
    properties.category_name,
    properties.name,
  ]
    .filter((value) => value !== null && value !== undefined)
    .join(' ')
    .toLowerCase()

  if (/住宅|小区|社区|居住|residential|community/.test(text)) return 'residential'
  if (/商业|购物|商场|超市|商业设施|shopping|commercial/.test(text)) return 'commercial'
  if (/医院|医疗|卫生|诊所|hospital|clinic|medical/.test(text)) return 'hospital'
  return null
}

function pointInRing(point: number[], ring: number[][]) {
  let inside = false
  for (let index = 0, previous = ring.length - 1; index < ring.length; previous = index++) {
    const currentPoint = ring[index]
    const previousPoint = ring[previous]
    const intersects =
      currentPoint[1] > point[1] !== previousPoint[1] > point[1] &&
      point[0] <
        ((previousPoint[0] - currentPoint[0]) * (point[1] - currentPoint[1])) /
          (previousPoint[1] - currentPoint[1]) +
          currentPoint[0]
    if (intersects) inside = !inside
  }
  return inside
}

function pointInGeometry(point: number[], geometry: any) {
  if (!geometry?.coordinates) return false
  if (geometry.type === 'Polygon') {
    const [outerRing, ...holes] = geometry.coordinates
    return Boolean(
      outerRing &&
        pointInRing(point, outerRing) &&
        !holes.some((ring: number[][]) => pointInRing(point, ring)),
    )
  }
  if (geometry.type === 'MultiPolygon') {
    return geometry.coordinates.some((polygon: number[][][]) => pointInGeometry(point, { type: 'Polygon', coordinates: polygon }))
  }
  return false
}

function deriveCoveredPoiCounts(demandInput: any, assignmentFeatures: any[], serviceAreaInput: any) {
  const demandFeatures = normalizeFeatureCollection(demandInput).features
  const serviceAreaFeatures = normalizeFeatureCollection(serviceAreaInput).features
  const assignmentsByDemand = new Map<string, any>()
  assignmentFeatures.forEach((feature: any) => {
    const demandId = feature?.properties?.demand_id
    if (demandId !== null && demandId !== undefined) {
      assignmentsByDemand.set(String(demandId), feature)
    }
  })

  const typedFeatures = demandFeatures.filter((feature: any) => classifyDemandPoi(feature?.properties || {}))
  if (!typedFeatures.length) {
    return { residential: null, commercial: null, hospital: null }
  }

  const counts = { residential: 0, commercial: 0, hospital: 0 }
  typedFeatures.forEach((feature: any) => {
    const type = classifyDemandPoi(feature?.properties || {}) as keyof typeof counts
    const properties = feature?.properties || {}
    const assignment = assignmentsByDemand.get(String(properties.demand_id))
    const explicitCovered = properties.covered ?? properties.is_covered
    const distance = firstFiniteNumber(assignment?.properties?.distance, properties.distance)
    const coordinates = feature?.geometry?.coordinates
    const coveredByServiceArea = serviceAreaFeatures.length && Array.isArray(coordinates)
      ? serviceAreaFeatures.some((area: any) => pointInGeometry(coordinates, area.geometry))
      : false
    const covered = explicitCovered !== undefined && explicitCovered !== null
      ? Boolean(explicitCovered)
      : serviceAreaFeatures.length
        ? coveredByServiceArea
        : distance !== null && distance <= 1500

    if (covered) counts[type] += 1
  })

  return counts
}

function createSiteIcon(color: string) {
  return `data:image/svg+xml;utf8,${encodeURIComponent(`
    <svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">
      <defs>
        <filter id="shadow" x="-50%" y="-50%" width="200%" height="200%">
          <feDropShadow dx="0" dy="5" stdDeviation="4" flood-color="rgba(15,59,99,0.28)"/>
        </filter>
      </defs>
      <g filter="url(#shadow)">
        <circle cx="24" cy="24" r="15" fill="${color}" stroke="#ffffff" stroke-width="3"/>
        <path d="M25.8 12.5L17.2 25.4H22.2L20.2 35.5L30.8 21.4H25.2L25.8 12.5Z" fill="#ffffff"/>
      </g>
    </svg>
  `)}`
}

function startMapSplitDrag() {
  if (!mapCompareRef.value) return
  document.body.style.cursor = 'col-resize'
  window.addEventListener('pointermove', handleMapSplitDrag)
  window.addEventListener('pointerup', stopMapSplitDrag, { once: true })
}

function handleMapSplitDrag(event: PointerEvent) {
  const container = mapCompareRef.value
  if (!container) return

  const rect = container.getBoundingClientRect()
  const nextSplit = ((event.clientX - rect.left) / rect.width) * 100
  mapSplit.value = Math.max(24, Math.min(76, nextSplit))

  requestAnimationFrame(() => {
    mapAContext?.map.updateSize()
    mapBContext?.map.updateSize()
  })
}

function stopMapSplitDrag() {
  window.removeEventListener('pointermove', handleMapSplitDrag)
  document.body.style.cursor = ''
}

function createMapContext(container: HTMLElement, theme: MapTheme) {
  const serviceLayer = new VectorLayer({
    source: new VectorSource(),
    style: new Style({
      fill: new Fill({ color: theme.areaFill }),
      stroke: new Stroke({ color: theme.areaStroke, width: 1.2 }),
    }),
  })

  const demandLayer = new VectorLayer({
    source: new VectorSource(),
    style: new Style({
      image: new CircleStyle({
        radius: 3,
        fill: new Fill({ color: 'rgba(59,130,246,0.25)' }),
        stroke: new Stroke({ color: 'rgba(255,255,255,0.75)', width: 0.8 }),
      }),
    }),
  })

  const lineLayer = new VectorLayer({
    source: new VectorSource(),
    style: new Style({
      stroke: new Stroke({ color: 'rgba(147,197,253,0.15)', width: 1 }),
    }),
  })

  const siteLayer = new VectorLayer({
    source: new VectorSource(),
    style: new Style({
      image: new Icon({
        src: createSiteIcon(theme.primary),
        anchor: [0.5, 0.5],
        imgSize: [48, 48],
      }),
    }),
  })

  const hoverLayer = new VectorLayer({
    source: new VectorSource(),
    style: new Style({
      image: new CircleStyle({
        radius: 5,
        fill: new Fill({ color: 'rgba(37,99,235,0.08)' }),
        stroke: new Stroke({ color: theme.primary, width: 1.4 }),
      }),
    }),
  })

  const map = new Map({
    target: container,
    layers: [
      new TileLayer({
        source: new Tianditu({ layerType: 'vec', key: TIANDITU_KEY, projection: MAP_PROJECTION }),
      }),
      new TileLayer({
        source: new Tianditu({ layerType: 'cva', key: TIANDITU_KEY, projection: MAP_PROJECTION }),
      }),
      serviceLayer,
      demandLayer,
      lineLayer,
      siteLayer,
      hoverLayer,
    ],
    view: new View({
      center: transform([114.3055, 30.5928], DATA_PROJECTION, MAP_PROJECTION),
      zoom: 11,
      minZoom: 6,
      maxZoom: 18,
      projection: MAP_PROJECTION,
    }),
  })

  return { map, serviceLayer, demandLayer, lineLayer, siteLayer, hoverLayer }
}

function setMapResult(context: MapContext | null, result: SolutionResult | null) {
  if (!context) return

  context.serviceLayer.getSource()?.clear()
  context.demandLayer.getSource()?.clear()
  context.lineLayer.getSource()?.clear()
  context.siteLayer.getSource()?.clear()

  if (!result) return

  const options = { dataProjection: DATA_PROJECTION, featureProjection: MAP_PROJECTION }
  context.serviceLayer.getSource()?.addFeatures(geojson.readFeatures(normalizeFeatureCollection(result.map_result.service_areas), options))
  context.demandLayer.getSource()?.addFeatures(geojson.readFeatures(normalizeFeatureCollection(result.map_result.demand_points), options))
  context.lineLayer.getSource()?.addFeatures(geojson.readFeatures(normalizeFeatureCollection(result.map_result.assignment_lines), options))
  context.siteLayer.getSource()?.addFeatures(geojson.readFeatures(normalizeFeatureCollection(result.map_result.selected_sites), options))
}

function fitMapToResult(context: MapContext | null, result: SolutionResult | null) {
  if (!context || !result) return

  const coords: number[][] = []
  const collect = (collection: any) => {
    normalizeFeatureCollection(collection).features.forEach((feature: any) => {
      const coordinates = feature?.geometry?.coordinates
      if (Array.isArray(coordinates) && typeof coordinates[0] === 'number' && typeof coordinates[1] === 'number') {
        coords.push([Number(coordinates[0]), Number(coordinates[1])])
      }
    })
  }

  collect(result.map_result.selected_sites)
  collect(result.map_result.demand_points)

  if (!coords.length) return

  const lngList = coords.map((item) => item[0])
  const latList = coords.map((item) => item[1])
  const minLng = Math.min(...lngList)
  const maxLng = Math.max(...lngList)
  const minLat = Math.min(...latList)
  const maxLat = Math.max(...latList)

  const bottomLeft = transform([minLng - 0.01, minLat - 0.01], DATA_PROJECTION, MAP_PROJECTION)
  const topRight = transform([maxLng + 0.01, maxLat + 0.01], DATA_PROJECTION, MAP_PROJECTION)

  context.map.getView().fit([bottomLeft[0], bottomLeft[1], topRight[0], topRight[1]], {
    padding: [36, 36, 36, 36],
    duration: 260,
    maxZoom: 14,
  })
}

function syncHover(contexts: MapContext[], coordinate: number[]) {
  contexts.forEach((context) => {
    context.hoverLayer.getSource()?.clear()
    context.hoverLayer.getSource()?.addFeature(new Feature({ geometry: new Point(coordinate) }))
  })
}

function bindMapSync(primary: MapContext, secondary: MapContext) {
  primary.map.on('moveend', () => {
    if (syncingView) return
    syncingView = true
    const primaryView = primary.map.getView()
    secondary.map.getView().setCenter(primaryView.getCenter())
    secondary.map.getView().setZoom(primaryView.getZoom() || 11)
    secondary.map.getView().setRotation(primaryView.getRotation())
    requestAnimationFrame(() => {
      syncingView = false
    })
  })

  primary.map.on('pointermove', (event: any) => {
    syncHover([primary, secondary], event.coordinate)
  })
}

function normalizeSchemeItem(item: any): SchemeItem {
  return {
    scheme_id: Number(item.scheme_id),
    scheme_name: item.scheme_name || `方案 ${item.scheme_id}`,
    model_type: item.model_type || 'unknown',
    site_count: Number(item.site_count ?? 0),
    coverage_rate: Number(item.coverage_rate ?? 0),
    average_distance: Number(item.average_distance ?? 0),
    maximum_distance: Number(item.maximum_distance ?? 0),
    total_cost: Number(item.total_cost ?? 0),
    fairness_index: item.fairness_index == null ? null : Number(item.fairness_index),
    created_at: item.created_at,
    decision_summary: item.decision_summary || item.decisionSummary,
    compareScore: null,
  }
}

function normalizeAnalysisResult(scheme: SchemeItem, payload: any): SolutionResult {
  const summary = payload?.summary || {}
  const coverageInfo = summary.service_coverage || {}
  const efficiencyInfo = summary.service_efficiency || {}
  const balanceInfo = summary.service_balance || {}
  const investmentInfo = summary.investment_summary || {}
  const planningEffect =
    summary.planning_effect ||
    summary.planning_effects ||
    payload?.planning_effect ||
    payload?.planning_effects ||
    {}
  const assignmentFeatures = normalizeFeatureCollection(payload?.map_result?.assignment_lines).features
  const poiCounts = deriveCoveredPoiCounts(
    payload?.map_result?.demand_points,
    assignmentFeatures,
    payload?.map_result?.service_areas,
  )
  const timedAssignments = assignmentFeatures
    .map((feature: any, index: number) => {
      const properties = feature?.properties || {}
      return {
        demandKey: String(properties.demand_id ?? properties.demandId ?? feature?.id ?? index),
        travelTime: firstFiniteNumber(
          properties.travel_time,
          properties.travelTime,
          properties.travel_time_min,
          properties.travel_minutes,
          properties.duration_min,
        ),
      }
    })
    .filter((item: any) => item.travelTime !== null)
  const timedDemandIds = new Set(timedAssignments.map((item: any) => item.demandKey))
  const reachableDemandIds = new Set(
    timedAssignments
      .filter((item: any) => Number(item.travelTime) <= 15)
      .map((item: any) => item.demandKey),
  )
  const derivedFifteenMinuteCoverage = timedDemandIds.size
    ? reachableDemandIds.size / timedDemandIds.size
    : null
  const derivedMaximumTravelTime = timedAssignments.length
    ? Math.max(...timedAssignments.map((item: any) => Number(item.travelTime)))
    : null
  const coverage = Number(coverageInfo.coverage_rate ?? scheme.coverage_rate ?? 0)
  const distance = Number(efficiencyInfo.average_distance ?? scheme.average_distance ?? 0)

  return {
    id: scheme.scheme_id,
    name: scheme.scheme_name,
    modelType: scheme.model_type,
    topSites: Array.isArray(summary.top_sites) ? summary.top_sites : [],
    map_result: {
      selected_sites: normalizeFeatureCollection(payload?.map_result?.selected_sites),
      demand_points: normalizeFeatureCollection(payload?.map_result?.demand_points),
      service_areas: normalizeFeatureCollection(payload?.map_result?.service_areas),
      assignment_lines: normalizeFeatureCollection(payload?.map_result?.assignment_lines),
    },
    summary: {
      coverage,
      distance,
      maxDistance: Number(efficiencyInfo.maximum_distance ?? scheme.maximum_distance ?? 0),
      balance: firstFiniteNumber(balanceInfo.balance_index, scheme.fairness_index),
      cost: Number(investmentInfo.total_cost ?? scheme.total_cost ?? 0),
      siteCount: Number(investmentInfo.site_count ?? coverageInfo.service_area_count ?? scheme.site_count ?? 0),
      totalDemandPoints: Number(coverageInfo.total_demand_points ?? 0),
      coveredDemandPoints: Number(coverageInfo.covered_demand_points ?? 0),
      coveredDemandText: `${coverageInfo.covered_demand_points ?? 0} / ${coverageInfo.total_demand_points ?? 0}`,
      averageTravelTime: firstFiniteNumber(
        efficiencyInfo.average_travel_time,
        efficiencyInfo.avg_travel_time,
        efficiencyInfo.average_service_time,
        efficiencyInfo.average_drive_time,
      ),
      maximumTravelTime: firstFiniteNumber(
        efficiencyInfo.maximum_travel_time,
        efficiencyInfo.max_travel_time,
        efficiencyInfo.maximum_service_time,
        efficiencyInfo.max_service_time,
        efficiencyInfo.max_drive_time,
      ) ?? derivedMaximumTravelTime,
      fifteenMinuteCoverage:
        firstFiniteNumber(
          efficiencyInfo.fifteen_minute_coverage,
          efficiencyInfo.fifteen_minute_coverage_rate,
          efficiencyInfo.coverage_15_minute,
          efficiencyInfo.coverage_15_min,
          efficiencyInfo.reachable_15_minute_rate,
          efficiencyInfo.reachable_15min_rate,
          efficiencyInfo.fifteen_minute_reachability,
          coverageInfo.fifteen_minute_coverage,
          coverageInfo.fifteen_minute_coverage_rate,
          planningEffect.fifteen_minute_coverage_rate,
          planningEffect.coverage_15_minute,
        ) ?? derivedFifteenMinuteCoverage,
      coveredResidentialCount: firstFiniteNumber(
        coverageInfo.covered_residential_count,
        coverageInfo.covered_residential_communities,
        planningEffect.covered_residential_count,
        planningEffect.covered_residential_communities,
      ) ?? poiCounts.residential,
      coveredCommercialCount: firstFiniteNumber(
        coverageInfo.covered_commercial_count,
        coverageInfo.covered_commercial_facilities,
        planningEffect.covered_commercial_count,
        planningEffect.covered_commercial_facilities,
      ) ?? poiCounts.commercial,
      coveredHospitalCount: firstFiniteNumber(
        coverageInfo.covered_hospital_count,
        coverageInfo.covered_hospitals,
        planningEffect.covered_hospital_count,
        planningEffect.covered_hospitals,
      ) ?? poiCounts.hospital,
      maxLoad: Number(balanceInfo.max_assigned_demand ?? 0),
      avgLoad: Number(balanceInfo.avg_assigned_demand ?? 0),
    },
  }
}

function displaySchemeMetrics(scheme: SchemeItem) {
  const result = resultMap[scheme.scheme_id]
  const compared = compareMetrics[scheme.scheme_id]
  return {
    coverage: result?.summary.coverage ?? compared?.coverage ?? scheme.coverage_rate,
    distance: result?.summary.distance ?? compared?.distance ?? scheme.average_distance,
    cost: result?.summary.cost ?? compared?.cost ?? scheme.total_cost,
  }
}

function decisionSummary(scheme: SchemeItem) {
  if (scheme.decision_summary) {
    return {
      recommendationLevel: scheme.decision_summary.recommendationLevel || '★★★☆☆',
      positioning: scheme.decision_summary.positioning || '综合规划方案',
      advantages: scheme.decision_summary.advantages || [],
      disadvantages: scheme.decision_summary.disadvantages || [],
    }
  }

  const metrics = displaySchemeMetrics(scheme)
  const selected = selectedSchemes.value
  const peerMetrics = selected
    .filter((item) => item.scheme_id !== scheme.scheme_id)
    .map((item) => displaySchemeMetrics(item))
  const peers = peerMetrics.length ? peerMetrics : schemes.value
    .filter((item) => item.scheme_id !== scheme.scheme_id)
    .map((item) => displaySchemeMetrics(item))
  const advantages: string[] = []
  const disadvantages: string[] = []
  const betterCoverage = peers.length === 0 || peers.every((peer) => metrics.coverage >= peer.coverage)
  const betterDistance = peers.length === 0 || peers.every((peer) => metrics.distance <= peer.distance)
  const betterCost = peers.length === 0 || peers.every((peer) => metrics.cost <= peer.cost)

  if (betterCoverage) advantages.push('覆盖需求能力较强')
  if (betterDistance) advantages.push('平均服务距离较低')
  if (betterCost) advantages.push('投资规模较低')
  if (!betterCoverage) disadvantages.push('覆盖范围相对有限')
  if (!betterDistance) disadvantages.push('平均服务距离相对较高')
  if (!betterCost) disadvantages.push('投资规模相对较高')

  const score = Number(presentationScore(rawSchemeScore(scheme)) ?? 0)
  const stars = score >= 85 ? '★★★★★' : score >= 70 ? '★★★★☆' : score >= 55 ? '★★★☆☆' : score >= 40 ? '★★☆☆☆' : '★☆☆☆☆'
  const positioningMap: Record<string, string> = {
    p_median: '距离优化方案',
    mclp: '最大覆盖方案',
    k_center: '最远距离控制方案',
    kmeans: '空间聚类布局方案',
  }

  return {
    recommendationLevel: stars,
    positioning: positioningMap[scheme.model_type] || '综合规划方案',
    advantages: advantages.slice(0, 2),
    disadvantages: disadvantages.slice(0, 2),
  }
}

async function loadSchemes() {
  loadingSchemes.value = true
  pageError.value = ''

  try {
    const response = await getSitingSchemes()
    const list = Array.isArray(response?.data?.schemes) ? response.data.schemes : []
    schemes.value = list.map(normalizeSchemeItem)
    selectedIds.value = schemes.value.slice(0, 2).map((item) => item.scheme_id)
    deleteSelectionIds.value = []
  } catch (error: any) {
    schemes.value = []
    selectedIds.value = []
    pageError.value = error?.message || '历史方案加载失败'
  } finally {
    loadingSchemes.value = false
  }
}

async function ensureResult(scheme: SchemeItem) {
  if (resultMap[scheme.scheme_id]) return
  const response = await getSitingSchemeAnalysis(scheme.scheme_id)
  const payload = response?.data || {}
  resultMap[scheme.scheme_id] = normalizeAnalysisResult(scheme, payload)
}

async function syncComparisonScores() {
  if (selectedIds.value.length < 2) {
    compareMeta.value = {
      method: 'AHP',
      weights: {},
      consistencyRatio: null,
      consistencyPassed: true,
      bestSchemeId: null,
    }
    schemes.value = schemes.value.map((item) => ({ ...item, compareScore: item.compareScore ?? null }))
    return
  }

  try {
    const response = await compareSitingSchemes({ scheme_ids: selectedIds.value.slice(0, 2) })
    const compared = Array.isArray(response?.data?.schemes) ? response.data.schemes : []
    compareMeta.value = {
      method: response?.data?.score_method || response?.data?.ahp?.method || 'AHP',
      weights: response?.data?.weights || response?.data?.ahp?.weights || {},
      consistencyRatio: Number.isFinite(Number(response?.data?.ahp?.consistency?.cr))
        ? Number(response.data.ahp.consistency.cr)
        : null,
      consistencyPassed: Boolean(response?.data?.ahp?.consistency?.passed ?? true),
      bestSchemeId: Number(response?.data?.best_scheme?.scheme_id || 0) || null,
    }
    const scoreMap = new Map<number, number | null>()
    compared.forEach((item: any) => {
      const schemeId = Number(item.scheme_id)
      // Prefer the backend's dynamic-policy final score. The metrics field is
      // retained only for compatibility with older comparison responses.
      const rawScore = item.final_score ?? item.metrics?.comprehensive_score
      scoreMap.set(
        schemeId,
        rawScore === null || rawScore === undefined || rawScore === ''
          ? null
          : Number(rawScore),
      )
      compareMetrics[schemeId] = {
        coverage: Number(item.metrics?.demand_coverage_rate ?? item.metrics?.coverage_rate ?? 0),
        distance: Number(item.metrics?.average_service_distance ?? item.metrics?.average_distance ?? 0),
        cost: Number(item.metrics?.estimated_investment ?? item.metrics?.total_cost ?? 0),
        costScore: Number(item.metrics?.score_breakdown?.cost),
      }
    })
    schemes.value = schemes.value.map((item) => ({
      ...item,
      compareScore: scoreMap.has(item.scheme_id) ? scoreMap.get(item.scheme_id)! : item.compareScore ?? null,
    }))
  } catch {}
}

async function syncSelectedSchemes() {
  if (!selectedSchemes.value.length) {
    setMapResult(mapAContext, null)
    setMapResult(mapBContext, null)
    renderCharts()
    return
  }

  pageError.value = ''

  try {
    await Promise.all(selectedSchemes.value.slice(0, 2).map((item) => ensureResult(item)))
    await syncComparisonScores()
    setMapResult(mapAContext, resultA.value)
    setMapResult(mapBContext, resultB.value)
    if (resultA.value) fitMapToResult(mapAContext, resultA.value)
    if (resultB.value) fitMapToResult(mapBContext, resultB.value)
    renderCharts()
  } catch (error: any) {
    pageError.value = error?.message || '方案分析结果加载失败'
  }
}

function toggleScheme(id: number) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((item) => item !== id)
    return
  }
  if (selectedIds.value.length >= 2) {
    selectedIds.value = [selectedIds.value[1], id]
    return
  }
  selectedIds.value = [...selectedIds.value, id]
}

function toggleManageMode() {
  manageMode.value = !manageMode.value
  if (!manageMode.value) {
    deleteSelectionIds.value = []
  }
}

function toggleDeleteSelection(id: number) {
  if (deleteSelectionIds.value.includes(id)) {
    deleteSelectionIds.value = deleteSelectionIds.value.filter((item) => item !== id)
    return
  }
  deleteSelectionIds.value = [...deleteSelectionIds.value, id]
}

function toggleSelectAllDelete() {
  if (allSchemesSelectedForDelete.value) {
    deleteSelectionIds.value = []
    return
  }
  deleteSelectionIds.value = schemes.value.map((item) => item.scheme_id)
}

async function removeSelectedSchemes() {
  if (!deleteSelectionIds.value.length) return
  const count = deleteSelectionIds.value.length
  const confirmed = window.confirm(`确认批量删除选中的 ${count} 条历史方案吗？删除后不可恢复。`)
  if (!confirmed) return

  deletingBatch.value = true
  pageError.value = ''

  try {
    const idsToDelete = [...deleteSelectionIds.value]
    await Promise.all(idsToDelete.map((id) => deleteSitingScheme(id)))
    idsToDelete.forEach((id) => {
      delete resultMap[id]
    })
    schemes.value = schemes.value.filter((scheme) => !idsToDelete.includes(scheme.scheme_id))
    selectedIds.value = selectedIds.value.filter((id) => !idsToDelete.includes(id))
    deleteSelectionIds.value = []
    if (selectedIds.value.length < 2) {
      const nextIds = schemes.value
        .filter((scheme) => !selectedIds.value.includes(scheme.scheme_id))
        .slice(0, 2 - selectedIds.value.length)
        .map((scheme) => scheme.scheme_id)
      selectedIds.value = [...selectedIds.value, ...nextIds]
    }
    if (!schemes.value.length) {
      manageMode.value = false
      compareMeta.value = {
        method: 'AHP',
        weights: {},
        consistencyRatio: null,
        consistencyPassed: true,
        bestSchemeId: null,
      }
    }
  } catch (error: any) {
    pageError.value = error?.message || '批量删除历史方案失败'
  } finally {
    deletingBatch.value = false
  }
}

function getBestScheme() {
  if (compareMeta.value.bestSchemeId != null) {
    const matched = selectedSchemes.value.find((item) => item.scheme_id === compareMeta.value.bestSchemeId)
    if (matched) return matched
  }
  const candidates = selectedSchemes.value.filter((item) => item.compareScore != null)
  if (!candidates.length) return null
  return candidates.slice().sort((a, b) => Number(b.compareScore) - Number(a.compareScore))[0]
}

async function ensureECharts() {
  if ((window as any).echarts) {
    echartsModule = (window as any).echarts
    return
  }

  await new Promise<void>((resolve, reject) => {
    const existed = document.querySelector('script[data-echarts-loader="true"]') as HTMLScriptElement | null
    if (existed) {
      existed.addEventListener('load', () => resolve(), { once: true })
      existed.addEventListener('error', () => reject(new Error('ECharts 加载失败')), { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = 'https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js'
    script.async = true
    script.dataset.echartsLoader = 'true'
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('ECharts 加载失败'))
    document.head.appendChild(script)
  })

  echartsModule = (window as any).echarts
}

function radarValues(result: SolutionResult | null, score?: number | null) {
  if (!result) return [0, 0, 0, 0, 0]
  const fallbackScore = buildAhpFallbackScore(result)
  return [
    Math.max(0, Math.min(100, metricRatio(result.summary.coverage) * 100)),
    // Keep the radar axis consistent with the AHP distance benchmark: 5000 m.
    inverseMetricScore(result.summary.distance, 5000),
    Math.max(0, Math.min(100, metricRatio(result.summary.balance) * 100)),
    costRadarScore(result),
    Math.max(0, Math.min(100, Number(presentationScore(score ?? fallbackScore) ?? 0))),
  ]
}

function costRadarScore(result: SolutionResult) {
  const backendScore = Number(compareMetrics[result.id]?.costScore)
  if (Number.isFinite(backendScore)) {
    return Math.max(0, Math.min(100, backendScore))
  }

  // Historical results may not have score_breakdown. Compare costs only
  // within the two visible schemes instead of using an unrelated fixed cap.
  const activeResults = [resultA.value, resultB.value].filter(Boolean) as SolutionResult[]
  const costs = activeResults
    .map((item) => Number(item.summary.cost))
    .filter((value) => Number.isFinite(value) && value >= 0)
  if (!costs.length || !Number.isFinite(Number(result.summary.cost))) return 0

  const minCost = Math.min(...costs)
  const maxCost = Math.max(...costs)
  if (maxCost === minCost) return 100

  return Math.max(0, Math.min(100,
    100 - ((Number(result.summary.cost) - minCost) / (maxCost - minCost)) * 100,
  ))
}

function buildAhpFallbackScore(result: SolutionResult | null) {
  if (!result) return 0

  const activeResults = [resultA.value, resultB.value].filter(Boolean) as SolutionResult[]
  const maxDistance = Math.max(...activeResults.map((item) => Number(item.summary.distance || 0)), 1)
  const maxCost = Math.max(...activeResults.map((item) => Number(item.summary.cost || 0)), 1)

  const coverageScore = metricRatio(result.summary.coverage) * 100
  const serviceEfficiencyScore = inverseMetricScore(result.summary.distance, maxDistance)
  const balanceScore = metricRatio(result.summary.balance) * 100
  const costScore = inverseMetricScore(result.summary.cost, maxCost)

  const weights = compareMeta.value.weights
  const coverageWeight = Number(weights.coverage ?? 0.4668)
  const efficiencyWeight = Number(weights.service_efficiency ?? 0.2771)
  const balanceWeight = Number(weights.spatial_balance ?? 0.1601)
  const costWeight = Number(weights.cost ?? 0.096)

  return (
    coverageScore * coverageWeight +
    serviceEfficiencyScore * efficiencyWeight +
    balanceScore * balanceWeight +
    costScore * costWeight
  )
}

function renderRadar() {
  const radarElement = radarRightRef.value
  if (!echartsModule || !radarElement) return
  if (radarHost !== radarElement) {
    radarChart?.dispose?.()
    radarChart = echartsModule.init(radarElement)
    radarHost = radarElement
  }

  radarChart.setOption({
    animationDuration: 400,
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, textStyle: { color: '#b7c8d2' } },
    radar: {
      radius: '62%',
      splitNumber: 5,
      axisName: { color: '#c8d6de' },
      splitArea: { areaStyle: { color: ['rgba(17,32,45,0.82)', 'rgba(10,21,32,0.82)'] } },
      splitLine: { lineStyle: { color: 'rgba(152,172,186,0.28)' } },
      axisLine: { lineStyle: { color: 'rgba(152,172,186,0.34)' } },
      indicator: [
        { name: '覆盖能力', max: 100 },
        { name: '距离效率', max: 100 },
        { name: '空间均衡', max: 100 },
        { name: '成本控制', max: 100 },
        { name: '综合评分', max: 100 },
      ],
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            name: '方案A',
            value: radarValues(resultA.value, schemeA.value?.compareScore),
            areaStyle: { color: 'rgba(37,99,235,0.14)' },
            lineStyle: { color: '#2563EB', width: 2 },
            itemStyle: { color: '#2563EB' },
          },
          {
            name: '方案B',
            value: radarValues(resultB.value, schemeB.value?.compareScore),
            areaStyle: { color: 'rgba(22,163,74,0.14)' },
            lineStyle: { color: '#16A34A', width: 2 },
            itemStyle: { color: '#16A34A' },
          },
        ],
      },
    ],
  })
}

function buildChartOption() {
  const categories = [schemeA.value?.scheme_name || '方案A', schemeB.value?.scheme_name || '方案B']

  if (activeTab.value === 'coverage') {
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['覆盖率'], top: 0, textStyle: { color: '#64748b' } },
      grid: { left: 42, right: 20, top: 38, bottom: 24 },
      xAxis: { type: 'category', data: categories, axisLabel: { color: '#64748b' } },
      yAxis: { type: 'value', axisLabel: { color: '#64748b' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.18)' } } },
      series: [
        {
          name: '覆盖率',
          type: 'bar',
          barWidth: 32,
          data: [
            { value: metricRatio(resultA.value?.summary.coverage) * 100, itemStyle: { color: '#2563EB' } },
            { value: metricRatio(resultB.value?.summary.coverage) * 100, itemStyle: { color: '#16A34A' } },
          ],
          itemStyle: { borderRadius: [10, 10, 0, 0] },
        },
      ],
    }
  }

  if (activeTab.value === 'efficiency') {
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['平均服务距离', '最大服务距离'], top: 0, textStyle: { color: '#64748b' } },
      grid: { left: 42, right: 20, top: 38, bottom: 24 },
      xAxis: { type: 'category', data: categories, axisLabel: { color: '#64748b' } },
      yAxis: { type: 'value', axisLabel: { color: '#64748b' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.18)' } } },
      series: [
        {
          name: '平均服务距离',
          type: 'bar',
          data: [
            { value: resultA.value?.summary.distance || 0, itemStyle: { color: '#2563EB' } },
            { value: resultB.value?.summary.distance || 0, itemStyle: { color: '#16A34A' } },
          ],
          itemStyle: { borderRadius: [10, 10, 0, 0] },
        },
        {
          name: '最大服务距离',
          type: 'bar',
          data: [
            { value: resultA.value?.summary.maxDistance || 0, itemStyle: { color: '#93C5FD' } },
            { value: resultB.value?.summary.maxDistance || 0, itemStyle: { color: '#86EFAC' } },
          ],
          itemStyle: { borderRadius: [10, 10, 0, 0] },
        },
      ],
    }
  }

  if (activeTab.value === 'balance') {
    return {
      tooltip: { trigger: 'axis' },
      legend: { data: ['均衡指数', '平均负载', '峰值负载'], top: 0, textStyle: { color: '#64748b' } },
      grid: { left: 42, right: 20, top: 38, bottom: 24 },
      xAxis: { type: 'category', data: categories, axisLabel: { color: '#64748b' } },
      yAxis: { type: 'value', axisLabel: { color: '#64748b' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.18)' } } },
      series: [
        {
          name: '均衡指数',
          type: 'line',
          data: [
            { value: metricRatio(resultA.value?.summary.balance) * 100, itemStyle: { color: '#2563EB' } },
            { value: metricRatio(resultB.value?.summary.balance) * 100, itemStyle: { color: '#16A34A' } },
          ],
          smooth: true,
          lineStyle: { color: '#64748B', width: 2 },
        },
        {
          name: '平均负载',
          type: 'bar',
          data: [
            { value: resultA.value?.summary.avgLoad || 0, itemStyle: { color: '#2563EB' } },
            { value: resultB.value?.summary.avgLoad || 0, itemStyle: { color: '#16A34A' } },
          ],
          itemStyle: { borderRadius: [10, 10, 0, 0] },
        },
        {
          name: '峰值负载',
          type: 'bar',
          data: [
            { value: resultA.value?.summary.maxLoad || 0, itemStyle: { color: '#93C5FD' } },
            { value: resultB.value?.summary.maxLoad || 0, itemStyle: { color: '#86EFAC' } },
          ],
          itemStyle: { borderRadius: [10, 10, 0, 0] },
        },
      ],
    }
  }

  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['总投资规模'], top: 0, textStyle: { color: '#64748b' } },
    grid: { left: 42, right: 20, top: 38, bottom: 24 },
    xAxis: { type: 'category', data: categories, axisLabel: { color: '#64748b' } },
    yAxis: { type: 'value', axisLabel: { color: '#64748b' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.18)' } } },
    series: [
      {
        name: '总投资规模',
        type: 'bar',
        data: [
          { value: resultA.value?.summary.cost || 0, itemStyle: { color: '#2563EB' } },
          { value: resultB.value?.summary.cost || 0, itemStyle: { color: '#16A34A' } },
        ],
        itemStyle: { borderRadius: [10, 10, 0, 0] },
      },
    ],
  }
}

function renderCharts() {
  renderRadar()

  if (!echartsModule || activeTab.value === 'summary') {
    bottomChart?.dispose?.()
    bottomChart = null
    bottomChartHost = null
    return
  }

  if (!chartRef.value) return

  // The chart DOM is recreated by v-if when switching from summary.
  // Rebind ECharts to the current element instead of reusing the detached one.
  if (bottomChartHost !== chartRef.value) {
    bottomChart?.dispose?.()
    bottomChart = echartsModule.init(chartRef.value)
    bottomChartHost = chartRef.value
  }
  bottomChart.setOption(buildChartOption(), true)
}

function resizeVisuals() {
  nextTick(() => {
    mapAContext?.map.updateSize()
    mapBContext?.map.updateSize()
    radarChart?.resize?.()
    bottomChart?.resize?.()
  })
}

function handleWindowResize() {
  resizeVisuals()
}

let resizeObserver: ResizeObserver | null = null

watch(
  selectedIds,
  async () => {
    await syncSelectedSchemes()
  },
  { deep: true },
)

watch(activeTab, () => {
  nextTick(() => {
    renderCharts()
    resizeVisuals()
  })
})

onMounted(async () => {
  if (mapARef.value) mapAContext = createMapContext(mapARef.value, themeA)
  if (mapBRef.value) mapBContext = createMapContext(mapBRef.value, themeB)
  if (mapAContext && mapBContext) {
    bindMapSync(mapAContext, mapBContext)
    bindMapSync(mapBContext, mapAContext)
  }

  try {
    await ensureECharts()
  } catch (error: any) {
    pageError.value = error?.message || '图表库加载失败'
  }

  await loadSchemes()
  await syncSelectedSchemes()
  nextTick(() => {
    renderCharts()
    resizeVisuals()
  })

  window.addEventListener('resize', handleWindowResize)
  if (typeof ResizeObserver !== 'undefined' && mapCompareRef.value) {
    resizeObserver = new ResizeObserver(() => resizeVisuals())
    resizeObserver.observe(mapCompareRef.value)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleWindowResize)
  resizeObserver?.disconnect()
  resizeObserver = null
  stopMapSplitDrag()
  mapAContext?.map.setTarget(undefined)
  mapBContext?.map.setTarget(undefined)
  radarChart?.dispose?.()
  radarHost = null
  bottomChart?.dispose?.()
  bottomChartHost = null
})
</script>

<style scoped>
:global(html),
:global(body),
:global(#app) {
  width: 100%;
  height: 100%;
  margin: 0;
  overflow: hidden;
}

:global(body) {
  background: #f5f8fc;
  font-family: "Microsoft YaHei", "Noto Sans SC", sans-serif;
}

.comparison-dashboard {
  --ink: #163a5f;
  --muted: #64748b;
  --blue: #2563eb;
  --green: #16a34a;
  --line: rgba(30, 100, 200, 0.1);
  height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  padding: 12px;
  color: var(--ink);
  background:
    radial-gradient(circle at 50% -20%, rgba(147, 197, 253, 0.18), transparent 34%),
    linear-gradient(135deg, #f8fbff 0%, #f1f6fb 100%);
}

.dashboard-header {
  flex: 0 0 82px;
  min-height: 0;
  display: grid;
  grid-template-columns: 300px minmax(0, 1fr) 220px;
  gap: 14px;
}

.dashboard-header > div,
.panel {
  background: rgba(255, 255, 255, 0.84);
  border: 1px solid rgba(30, 100, 200, 0.07);
  border-radius: 18px;
  box-shadow: 0 8px 28px rgba(30, 80, 150, 0.07);
  backdrop-filter: blur(10px);
}

.header-title,
.header-recommendation {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 14px 20px;
}

.header-title span,
.panel-head span,
.header-recommendation span {
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.03em;
}

.header-title strong {
  margin-top: 5px;
  color: var(--ink);
  font-size: 24px;
  font-weight: 700;
  line-height: 1.1;
}

.header-schemes {
  display: flex;
  align-items: stretch;
  justify-content: center;
  gap: 12px;
  min-width: 0;
  padding: 10px 14px;
}

.scheme-chip {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 9px 14px;
  border-left: 3px solid var(--blue);
  border-radius: 10px;
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.08), rgba(255, 255, 255, 0.1));
}

.scheme-chip-b {
  border-left-color: var(--green);
  background: linear-gradient(90deg, rgba(22, 163, 74, 0.08), rgba(255, 255, 255, 0.1));
}

.scheme-chip span,
.scheme-chip em {
  overflow: hidden;
  color: var(--muted);
  font-size: 11px;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scheme-chip strong {
  margin: 3px 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 16px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scheme-vs {
  align-self: center;
  color: var(--blue);
  font-size: 20px;
  font-weight: 800;
}

.header-recommendation {
  align-items: flex-end;
  text-align: right;
}

.header-recommendation strong {
  max-width: 100%;
  margin-top: 4px;
  overflow: hidden;
  color: var(--blue);
  font-size: 17px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-recommendation em {
  margin-top: 3px;
  color: var(--muted);
  font-size: 11px;
  font-style: normal;
}

.dashboard-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr) 300px;
  gap: 14px;
  padding-top: 14px;
}

.left-panel,
.right-panel,
.center-panel {
  min-height: 0;
}

.left-panel,
.right-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: rgba(37, 99, 235, 0.28) transparent;
}

.center-panel {
  display: grid;
  grid-template-rows: minmax(0, 1fr) 34px 214px;
  gap: 12px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 16px 9px;
}

.panel-head strong {
  display: block;
  margin-top: 4px;
  color: var(--ink);
  font-size: 18px;
  font-weight: 700;
  line-height: 1.2;
}

.panel-head em {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
}

.scheme-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 0 16px 8px;
}

.toolbar-btn {
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 6px 10px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.72);
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.toolbar-btn:hover {
  border-color: rgba(37, 99, 235, 0.35);
  color: var(--blue);
}

.toolbar-btn.danger {
  border-color: rgba(239, 68, 68, 0.18);
  color: #dc2626;
}

.toolbar-btn:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.scheme-list {
  display: flex;
  flex-direction: column;
  padding: 0 10px 10px;
}

.scheme-option {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 9px;
  min-width: 0;
  padding: 12px 7px;
  border-bottom: 1px solid rgba(30, 100, 200, 0.08);
  border-left: 3px solid transparent;
  border-radius: 10px;
  cursor: pointer;
}

.scheme-option:hover {
  background: rgba(37, 99, 235, 0.045);
}

.scheme-option.active {
  border-left-color: var(--blue);
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.1), rgba(255, 255, 255, 0));
}

.scheme-option input {
  flex: 0 0 auto;
  margin-top: 3px;
  accent-color: var(--blue);
}

.delete-select-checkbox {
  margin-left: 2px;
}

.scheme-option-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 3px;
  padding-right: 34px;
}

.scheme-option-copy strong {
  overflow: hidden;
  color: var(--ink);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.35;
  text-overflow: ellipsis;
}

.scheme-option-copy span,
.scheme-option-copy small {
  overflow: hidden;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.45;
  text-overflow: ellipsis;
}

.decision-summary {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 3px 0;
  padding: 5px 7px;
  border-radius: 7px;
  background: rgba(37, 99, 235, 0.045);
}

.decision-summary-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.decision-summary-head span {
  overflow: hidden;
  color: var(--blue);
  font-size: 10px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.decision-summary-head b {
  color: #f59e0b;
  font-size: 10px;
  letter-spacing: 1px;
  white-space: nowrap;
}

.decision-summary small {
  font-size: 10px;
  line-height: 1.4;
}

.decision-advantage {
  color: #15803d;
}

.decision-disadvantage {
  color: #b45309;
}

.scheme-score {
  position: absolute;
  top: 15px;
  right: 7px;
  min-width: 34px;
  color: var(--blue);
  text-align: right;
}

.scheme-score b {
  display: block;
  font-size: 19px;
  line-height: 1;
}

.scheme-score small {
  color: var(--muted);
  font-size: 10px;
}

.scheme-score-inline {
  color: var(--blue) !important;
}

.delete-scheme-btn {
  position: absolute;
  top: 8px;
  right: 5px;
  z-index: 1;
  border: 0;
  padding: 2px 0;
  color: #dc2626;
  background: transparent;
  font-size: 10px;
  cursor: pointer;
}

.delete-scheme-btn:disabled {
  cursor: wait;
  opacity: 0.55;
}

.empty-state {
  padding: 18px 16px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.map-grid {
  min-height: 0;
}

.map-compare {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border: 1px solid rgba(30, 100, 200, 0.08);
  border-radius: 18px;
  background: #eaf1f7;
  box-shadow: 0 8px 28px rgba(30, 80, 150, 0.07);
}

.map-panel {
  position: absolute;
  top: 0;
  bottom: 0;
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.55);
}

.map-panel-a {
  left: 0;
  border-right: 1px solid rgba(37, 99, 235, 0.18);
}

.map-panel-b {
  border-left: 1px solid rgba(22, 163, 74, 0.18);
}

.map-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 58px;
  padding: 10px 14px 8px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.96), rgba(255, 255, 255, 0.55));
}

.map-panel-head span {
  color: var(--muted);
  font-size: 11px;
  font-weight: 700;
}

.map-panel-head strong {
  display: block;
  max-width: 100%;
  margin-top: 2px;
  overflow: hidden;
  color: var(--ink);
  font-size: 16px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.map-panel-head em {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 10px;
  font-style: normal;
  font-weight: 700;
  white-space: nowrap;
}

.map-box {
  flex: 1;
  min-height: 0;
  margin: 0 8px 8px;
  overflow: hidden;
  border: 1px solid rgba(30, 100, 200, 0.08);
  border-radius: 12px;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.76), rgba(244, 248, 252, 0.9)),
    radial-gradient(circle at 20% 20%, rgba(147, 197, 253, 0.2), transparent 32%),
    radial-gradient(circle at 80% 20%, rgba(34, 197, 94, 0.12), transparent 26%),
    #edf3f8;
}

.map-divider {
  position: absolute;
  top: 0;
  bottom: 0;
  z-index: 20;
  width: 16px;
  transform: translateX(-50%);
  border-right: 1px solid rgba(255, 255, 255, 0.95);
  border-left: 1px solid rgba(37, 99, 235, 0.18);
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.08), rgba(255, 255, 255, 0.8), rgba(22, 163, 74, 0.08));
  cursor: col-resize;
}

.map-divider button {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 34px;
  height: 34px;
  transform: translate(-50%, -50%);
  border: 1px solid rgba(30, 100, 200, 0.14);
  border-radius: 50%;
  color: var(--blue);
  background: #ffffff;
  box-shadow: 0 6px 18px rgba(30, 80, 150, 0.18);
  font-size: 19px;
  line-height: 1;
  cursor: col-resize;
}

.map-divider:hover button {
  color: #ffffff;
  background: var(--blue);
}

.legend-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 20px;
  padding: 0 16px;
  border-radius: 12px;
  box-shadow: none;
  background: rgba(255, 255, 255, 0.58);
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 700;
}

.legend-dot,
.legend-ring {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
}

.legend-dot.site-a,
.legend-dot.site-b {
  border: 1px solid rgba(255, 255, 255, 0.95);
  background-repeat: no-repeat;
  background-position: center;
  background-size: 65% 65%;
  box-shadow: 0 2px 5px rgba(15, 59, 99, 0.18);
}

.legend-dot.site-a {
  background-color: var(--blue);
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 20'%3E%3Cpath d='M9.8 0.8 2.7 10.2h4.1l-1.4 9 7.9-11.2H9.1Z' fill='white'/%3E%3C/svg%3E");
}

.legend-dot.site-b {
  background-color: var(--green);
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 20'%3E%3Cpath d='M9.8 0.8 2.7 10.2h4.1l-1.4 9 7.9-11.2H9.1Z' fill='white'/%3E%3C/svg%3E");
}
.legend-dot.demand { background: rgba(59, 130, 246, 0.35); }
.legend-ring { background: rgba(59, 130, 246, 0.12); border: 1px solid rgba(96, 165, 250, 0.9); }

.chart-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.chart-box {
  height: 260px;
}

.chart-box-large {
  height: 156px;
  padding: 0 10px 8px;
}

.tab-group {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.tab-group button {
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 7px 11px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.68);
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.tab-group button:hover {
  color: var(--blue);
  border-color: rgba(37, 99, 235, 0.3);
}

.tab-group button.active {
  border-color: var(--blue);
  color: #ffffff;
  background: var(--blue);
}

.summary-pane {
  flex: 1;
  margin: 0 16px 14px;
  padding: 14px;
  border-top: 1px solid rgba(30, 100, 200, 0.1);
  color: var(--muted);
  font-size: 12px;
  line-height: 1.75;
}

.metric-card {
  margin: 0 16px;
  padding: 11px 0;
  border-bottom: 1px solid rgba(30, 100, 200, 0.08);
  background: transparent;
}

.metric-card:last-child {
  border-bottom: 0;
}

.metric-title {
  margin-bottom: 9px;
  color: var(--ink);
  font-size: 14px;
  font-weight: 700;
}

.metric-rows,
.metric-values {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.metric-row {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.metric-row span,
.metric-values span {
  color: var(--muted);
  font-size: 11px;
}

.metric-row strong,
.metric-values strong {
  color: #0f3b63;
  font-size: 16px;
  font-weight: 700;
}

.metric-values > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.progress-track {
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: #e3eaf2;
}

.progress-track i {
  display: block;
  height: 100%;
  border-radius: inherit;
}

.bar-a { background: linear-gradient(90deg, #2563eb, #38bdf8); }
.bar-b { background: linear-gradient(90deg, #22c55e, #16a34a); }

.radar-panel {
  min-height: 360px;
}

.score-strip {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 0 16px 8px;
}

.score-pill {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 9px;
  background: rgba(37, 99, 235, 0.06);
}

.score-pill-b { background: rgba(22, 163, 74, 0.06); }

.score-pill span {
  color: var(--muted);
  font-size: 10px;
}

.score-pill strong {
  color: var(--blue);
  font-size: 20px;
  font-weight: 700;
}

.score-pill-b strong { color: var(--green); }

.score-pill small {
  margin-left: 2px;
  color: var(--muted);
  font-size: 10px;
}

.evaluation-weights {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 0 16px;
}

.evaluation-weights span {
  padding: 3px 6px;
  border: 1px solid rgba(30, 100, 200, 0.08);
  border-radius: 999px;
  color: var(--muted);
  background: rgba(248, 251, 255, 0.8);
  font-size: 9px;
}

.radar-panel .chart-box {
  height: 235px;
}

.decision-panel {
  padding-bottom: 12px;
}

.decision-panel .panel-head strong {
  max-width: 210px;
  overflow: hidden;
  color: var(--blue);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recommendation-reasons {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 0 16px;
}

.recommendation-reason {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  color: var(--ink);
  font-size: 11px;
  line-height: 1.55;
}

.recommendation-reason i {
  display: inline-flex;
  flex: 0 0 18px;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  color: #ffffff;
  background: var(--blue);
  font-size: 10px;
  font-style: normal;
  font-weight: 700;
}

.decision-note {
  margin: 10px 16px 0;
  padding-top: 8px;
  border-top: 1px solid rgba(30, 100, 200, 0.08);
  color: #94a3b8;
  font-size: 10px;
  line-height: 1.5;
}

.planning-effect-panel {
  padding-bottom: 10px;
}

.effect-columns,
.effect-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 70px 70px;
  align-items: center;
  gap: 6px;
}

.effect-columns { margin: 0 16px; }

.effect-columns-head {
  padding: 0 0 6px;
  color: #94a3b8;
  font-size: 10px;
}

.effect-columns-head b {
  color: var(--blue);
  font-size: 10px;
  text-align: right;
}

.effect-columns-head b:last-child { color: var(--green); }

.effect-group {
  margin: 0 16px 10px;
  padding: 8px 0;
  border-top: 1px solid rgba(30, 100, 200, 0.1);
}

.effect-group h4 {
  margin: 0 0 5px;
  color: var(--ink);
  font-size: 12px;
  font-weight: 700;
}

.effect-row {
  min-height: 26px;
  border-top: 1px solid rgba(30, 100, 200, 0.055);
}

.effect-row:first-of-type { border-top: 0; }

.effect-row span,
.effect-row strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.effect-row span {
  color: var(--muted);
  font-size: 10px;
}

.effect-row strong {
  color: #0f3b63;
  font-size: 10px;
  font-weight: 700;
  text-align: right;
}

.effect-note {
  margin: 7px 0 0;
  color: #94a3b8;
  font-size: 9px;
  line-height: 1.45;
}

.floating-error {
  position: fixed;
  right: 18px;
  bottom: 18px;
  z-index: 50;
  max-width: 420px;
  padding: 11px 14px;
  border-radius: 10px;
  color: #ffffff;
  background: rgba(220, 38, 38, 0.92);
  box-shadow: 0 10px 24px rgba(153, 27, 27, 0.24);
  font-size: 12px;
}

@media (max-width: 1600px) {
  .dashboard-body {
    grid-template-columns: 240px minmax(0, 1fr) 280px;
  }

  .dashboard-header {
    grid-template-columns: 270px minmax(0, 1fr) 190px;
  }
}

@media (max-width: 1180px) {
  .comparison-dashboard { padding: 8px; }
  .dashboard-body { grid-template-columns: 220px minmax(0, 1fr) 260px; gap: 9px; }
  .dashboard-header { grid-template-columns: 240px minmax(0, 1fr) 170px; gap: 9px; }
  .header-title strong { font-size: 20px; }
  .scheme-chip strong { font-size: 14px; }
  .scheme-chip em { display: none; }
}

/* Continuous cockpit regions: keep boundaries readable without card stacking. */
.dashboard-header {
  position: relative;
  gap: 0;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(30, 100, 200, 0.12);
}

.dashboard-header > div {
  border: 0;
  border-radius: 0;
  box-shadow: none;
  background: transparent;
}

.header-title {
  border-right: 1px solid rgba(30, 100, 200, 0.12) !important;
}

.header-recommendation {
  border-left: 1px solid rgba(30, 100, 200, 0.12) !important;
}

.header-schemes {
  padding-right: 20px;
  padding-left: 20px;
}

.dashboard-body {
  grid-template-columns: 260px minmax(0, 1fr) 300px;
  gap: 0;
}

.left-panel,
.right-panel {
  gap: 0;
  padding: 0 16px;
  background: rgba(247, 250, 253, 0.72);
}

.left-panel {
  border-right: 1px solid rgba(30, 100, 200, 0.12);
}

.right-panel {
  border-left: 1px solid rgba(30, 100, 200, 0.12);
}

.left-panel > .panel,
.right-panel > .panel {
  border: 0;
  border-radius: 0;
  box-shadow: none;
  background: transparent;
}

.left-panel > .panel + .panel,
.right-panel > .panel + .panel {
  border-top: 1px solid rgba(30, 100, 200, 0.1);
}

.left-panel .panel-head,
.right-panel .panel-head {
  padding-right: 0;
  padding-left: 0;
}

.left-panel .scheme-list {
  padding-right: 0;
  padding-left: 0;
}

.scheme-option {
  min-height: 132px;
  padding: 18px 6px 18px 4px;
  border-bottom: 1px solid rgba(30, 100, 200, 0.11);
  border-left-width: 2px;
  border-radius: 0;
}

.scheme-option + .scheme-option {
  margin-top: 2px;
}

.scheme-option.active {
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.1), rgba(37, 99, 235, 0));
}

.decision-summary {
  margin-top: 8px;
  padding: 0;
  border-radius: 0;
  background: transparent;
}

.decision-summary-head span {
  font-size: 11px;
}

.decision-summary-head b {
  font-size: 11px;
}

.decision-summary small {
  font-size: 10px;
}

.center-panel {
  gap: 0;
  grid-template-rows: minmax(0, 1fr) 214px;
  background: rgba(255, 255, 255, 0.25);
}

.map-grid {
  min-height: 0;
  padding: 0 12px 10px;
}

.map-compare {
  border: 0;
  border-radius: 14px;
  box-shadow: none;
}

.map-panel-head {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  z-index: 8;
  min-height: auto;
  padding: 12px 14px 26px;
  pointer-events: none;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.94), rgba(255, 255, 255, 0));
}

.map-panel-head strong {
  font-size: 17px;
}

.map-box {
  margin: 0;
  border: 0;
  border-radius: 0;
}

.map-floating-legend {
  position: absolute;
  bottom: 14px;
  z-index: 14;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 11px;
  border: 1px solid rgba(30, 100, 200, 0.12);
  border-radius: 10px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.86);
  box-shadow: 0 6px 18px rgba(30, 80, 150, 0.12);
  backdrop-filter: blur(8px);
  font-size: 10px;
  pointer-events: none;
}

.map-floating-legend-a {
  left: 14px;
}

.map-floating-legend-b {
  right: 14px;
}

.map-floating-legend strong {
  color: var(--ink);
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}

.map-floating-legend .legend-item {
  gap: 5px;
  color: var(--muted);
  font-size: 10px;
  font-weight: 600;
  white-space: nowrap;
}

.map-floating-legend .legend-dot,
.map-floating-legend .legend-ring {
  width: 9px;
  height: 9px;
}

.legend-panel {
  margin: 0 12px;
  border-top: 1px solid rgba(30, 100, 200, 0.1);
  border-bottom: 1px solid rgba(30, 100, 200, 0.1);
  border-right: 0;
  border-left: 0;
  border-radius: 0;
  box-shadow: none;
  background: transparent;
}

.chart-panel {
  margin: 0 12px;
  border: 0;
  border-top: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 0;
  box-shadow: none;
  background: transparent;
}

.chart-panel .panel-head {
  padding-right: 0;
  padding-left: 0;
}

.right-panel .metric-card {
  margin-right: 0;
  margin-left: 0;
  padding: 15px 0;
}

.right-panel .metric-title {
  font-size: 14px;
}

.right-panel .radar-panel,
.right-panel .decision-panel,
.right-panel .planning-effect-panel {
  padding-top: 4px;
}

.right-panel .score-strip,
.right-panel .evaluation-weights,
.right-panel .recommendation-reasons {
  padding-right: 0;
  padding-left: 0;
}

.right-panel .decision-note {
  margin-right: 0;
  margin-left: 0;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1fr) 260px;
  }

  .left-panel,
  .right-panel {
    padding-right: 12px;
    padding-left: 12px;
  }

  .map-grid,
  .chart-panel {
    margin-right: 8px;
    margin-left: 8px;
  }

  .map-floating-legend {
    gap: 6px;
    padding: 7px 8px;
  }

  .map-floating-legend .legend-item:nth-last-child(-n + 2) {
    display: none;
  }
}

/* This view now grows vertically so detailed planning results remain accessible. */
:global(html),
:global(body),
:global(#app) {
  height: auto;
  min-height: 100%;
  overflow-x: hidden;
  overflow-y: auto;
}

.comparison-dashboard {
  height: auto;
  min-height: 100vh;
  overflow: visible;
}

.dashboard-header {
  flex: 0 0 82px;
}

.dashboard-body {
  flex: 0 0 auto;
  min-height: calc(100vh - 108px);
  height: auto;
  align-items: start;
  grid-template-columns: 292px minmax(0, 1fr) 310px;
}

.left-panel,
.right-panel {
  height: auto;
  max-height: none;
  overflow: visible;
}

.center-panel {
  height: auto;
  min-height: calc(100vh - 108px);
  grid-template-rows: minmax(620px, 1fr) 214px auto;
}

.map-grid {
  min-height: 620px;
}

.scheme-option {
  min-height: 166px;
  padding-top: 20px;
  padding-bottom: 20px;
}

.scheme-option-copy {
  padding-right: 76px;
}

.scheme-score {
  top: 52px;
  right: 7px;
  min-width: 58px;
}

.scheme-score b {
  color: var(--blue);
  font-size: 27px;
  font-weight: 800;
}

.scheme-score small {
  font-size: 11px;
}

.delete-scheme-btn {
  top: 13px;
  right: 7px;
  padding: 4px 7px;
  border: 1px solid rgba(239, 68, 68, 0.18);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.8);
  font-size: 11px;
}

.center-panel > .planning-effect-panel {
  margin: 0 12px 18px;
  border: 0;
  border-top: 1px solid rgba(30, 100, 200, 0.12);
  border-radius: 0;
  box-shadow: none;
  background: transparent;
}

.center-panel > .planning-effect-panel .panel-head {
  padding-right: 0;
  padding-left: 0;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-group {
  margin-right: 0;
  margin-left: 0;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 250px minmax(0, 1fr) 280px;
  }

  .center-panel {
    min-height: calc(100vh - 100px);
  }
}

/* Narrow, clearly separated decision rail and readable analysis width. */
.dashboard-body {
  column-gap: 16px;
  grid-template-columns: 292px minmax(0, 1fr) 280px;
}

.center-panel {
  padding-right: 16px;
  border-right: 1px solid rgba(30, 100, 200, 0.1);
}

.right-panel {
  padding-right: 12px;
  padding-left: 12px;
  border-left: 0;
  background: linear-gradient(180deg, rgba(238, 246, 252, 0.82), rgba(247, 250, 253, 0.58));
}

.center-panel > .chart-panel,
.center-panel > .planning-effect-panel {
  width: min(calc(100% - 24px), 920px);
  box-sizing: border-box;
  justify-self: start;
  margin-right: 0;
  margin-left: 12px;
}

.center-panel > .chart-panel {
  min-height: 214px;
}

.center-panel > .planning-effect-panel {
  padding-bottom: 18px;
}

.center-panel > .planning-effect-panel .panel-head {
  padding-top: 18px;
  padding-bottom: 14px;
}

.center-panel > .planning-effect-panel .panel-head span {
  font-size: 13px;
}

.center-panel > .planning-effect-panel .panel-head strong {
  font-size: 20px;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 132px 132px;
  gap: 14px;
}

.center-panel > .planning-effect-panel .effect-columns-head {
  padding-bottom: 9px;
  font-size: 12px;
}

.center-panel > .planning-effect-panel .effect-columns-head b {
  font-size: 13px;
}

.center-panel > .planning-effect-panel .effect-group {
  padding-top: 12px;
  padding-bottom: 12px;
}

.center-panel > .planning-effect-panel .effect-group h4 {
  margin-bottom: 8px;
  font-size: 15px;
}

.center-panel > .planning-effect-panel .effect-row {
  min-height: 36px;
}

.center-panel > .planning-effect-panel .effect-row span,
.center-panel > .planning-effect-panel .effect-row strong {
  font-size: 13px;
}

.center-panel > .planning-effect-panel .effect-note {
  margin-top: 10px;
  font-size: 11px;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 250px minmax(0, 1fr) 255px;
  }

  .center-panel {
    padding-right: 10px;
  }

  .right-panel {
    padding-right: 9px;
    padding-left: 9px;
  }

  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 106px 106px;
    gap: 9px;
  }
}

/* Reflow the cockpit into history + workspace regions. */
.dashboard-body {
  display: grid;
  grid-template-columns: 238px minmax(0, 1.18fr) minmax(270px, 0.82fr);
  grid-template-areas:
    'history map map'
    'history metrics metrics'
    'history radar planning'
    'history chart decision';
  align-items: start;
  column-gap: 14px;
  row-gap: 14px;
}

.left-panel {
  grid-area: history;
  position: sticky;
  top: 14px;
  align-self: start;
  max-height: calc(100vh - 122px);
  overflow-y: auto;
  padding-right: 4px;
}

.center-panel,
.right-panel {
  display: contents;
}

.map-grid {
  grid-area: map;
  height: 560px;
  min-height: 560px;
}

.right-panel > .panel:first-child {
  grid-area: metrics;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: stretch;
  column-gap: 0;
  padding-bottom: 12px;
}

.right-panel > .panel:first-child > .panel-head {
  grid-column: 1 / -1;
}

.right-panel > .panel:first-child .metric-card {
  min-width: 0;
  margin: 0;
  padding: 12px 16px 14px;
  border-right: 1px solid rgba(30, 100, 200, 0.1);
  border-bottom: 0;
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-right: 0;
}

.right-panel > .panel:first-child .metric-title {
  min-height: 36px;
  margin-bottom: 10px;
  font-size: 16px;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 13px;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 18px;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 44px minmax(0, 1fr);
  gap: 7px;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: 1 / -1;
  justify-self: end;
  margin-top: -2px;
}

.radar-panel-right {
  grid-area: radar;
  min-height: 390px;
}

.center-panel > .planning-effect-panel {
  grid-area: planning;
  width: auto;
  min-width: 0;
  margin: 0;
  padding: 0 0 18px;
}

.center-panel > .chart-panel {
  grid-area: chart;
  width: auto;
  min-width: 0;
  min-height: 300px;
  margin: 0;
}

.right-panel > .decision-panel {
  grid-area: decision;
  min-height: 300px;
}

.chart-panel .panel-head strong,
.center-panel > .planning-effect-panel .panel-head strong,
.right-panel > .decision-panel .panel-head strong {
  font-size: 20px;
}

.chart-panel .tab-group button {
  padding: 8px 13px;
  font-size: 13px;
}

.chart-box-large {
  height: 220px;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 112px 112px;
  gap: 12px;
}

.center-panel > .planning-effect-panel .effect-row span,
.center-panel > .planning-effect-panel .effect-row strong {
  font-size: 13px;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1.12fr) minmax(250px, 0.88fr);
  }

  .map-grid {
    height: 500px;
    min-height: 500px;
  }

  .right-panel > .panel:first-child {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .right-panel > .panel:first-child .metric-card:nth-of-type(odd) {
    border-right: 1px solid rgba(30, 100, 200, 0.1);
  }

  .right-panel > .panel:first-child .metric-card:nth-of-type(even) {
    border-right: 0;
  }
}

@media (max-width: 760px) {
  .dashboard-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'history'
      'map'
      'metrics'
      'radar'
      'planning'
      'chart'
      'decision';
  }

  .left-panel {
    position: static;
    max-height: none;
    overflow: visible;
  }

  .map-grid {
    height: 460px;
    min-height: 460px;
  }

  .right-panel > .panel:first-child {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 92px 92px;
  }
}

/* Decision cockpit: map first, metrics second, evaluation third. */
.dashboard-body {
  grid-template-columns: 238px minmax(0, 1.18fr) minmax(270px, 0.82fr);
  grid-template-areas:
    'history map map'
    'history metrics metrics'
    'history radar planning'
    'history chart decision';
  column-gap: 14px;
  row-gap: 16px;
}

.left-panel {
  grid-area: history;
  position: sticky;
  top: 14px;
  max-height: calc(100vh - 122px);
  overflow-y: auto;
  padding-right: 4px;
}

.scheme-option {
  min-height: 194px;
  padding-top: 20px;
  padding-bottom: 22px;
}

.scheme-option-copy {
  gap: 5px;
  padding-right: 78px;
}

.scheme-metrics {
  display: flex !important;
  flex-direction: column;
  gap: 3px;
  margin-top: 4px;
  overflow: visible !important;
}

.scheme-metrics span {
  display: block;
  overflow: visible !important;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
  white-space: nowrap;
}

.scheme-metrics .scheme-cost-line {
  color: var(--ink);
  font-weight: 700;
}

.map-grid {
  grid-area: map;
  height: 620px;
  min-height: 620px;
}

.map-panel-head {
  position: absolute;
  top: 12px;
  right: 14px;
  left: 14px;
  z-index: 12;
  min-height: 0;
  padding: 9px 12px;
  border: 1px solid rgba(255, 255, 255, 0.82);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 6px 16px rgba(30, 80, 150, 0.1);
  backdrop-filter: blur(8px);
}

.map-panel-head strong {
  font-size: 17px;
}

.map-box {
  height: 100%;
  margin: 0;
  border: 0;
  border-radius: 16px;
}

.right-panel > .panel:first-child {
  grid-area: metrics;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding-bottom: 12px;
}

.right-panel > .panel:first-child > .panel-head {
  grid-column: 1 / -1;
}

.right-panel > .panel:first-child .metric-card {
  margin: 0;
  padding: 13px 16px 15px;
  border-right: 1px solid rgba(30, 100, 200, 0.1);
  border-bottom: 0;
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-right: 0;
}

.right-panel > .panel:first-child .metric-title {
  min-height: 38px;
  margin-bottom: 10px;
  font-size: 16px;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 13px;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 18px;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 44px minmax(0, 1fr);
  gap: 7px;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: 1 / -1;
  justify-self: end;
}

.radar-panel-right {
  grid-area: radar;
  min-height: 410px;
  border-right: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 14px 0 0 14px;
  box-shadow: none;
}

.center-panel > .planning-effect-panel {
  grid-area: planning;
  width: auto;
  min-width: 0;
  margin: 0;
  padding: 0 0 18px;
  border-radius: 0 14px 14px 0;
  box-shadow: none;
}

.center-panel > .chart-panel {
  grid-area: chart;
  width: auto;
  min-width: 0;
  min-height: 300px;
  margin: 0;
  box-shadow: none;
}

.right-panel > .decision-panel {
  grid-area: decision;
  min-height: 300px;
  box-shadow: none;
}

.radar-panel-right,
.center-panel > .planning-effect-panel,
.center-panel > .chart-panel,
.right-panel > .decision-panel {
  border-top: 1px solid rgba(30, 100, 200, 0.1);
  border-bottom: 1px solid rgba(30, 100, 200, 0.1);
  background: rgba(255, 255, 255, 0.52);
}

.chart-panel .panel-head strong,
.center-panel > .planning-effect-panel .panel-head strong,
.right-panel > .decision-panel .panel-head strong {
  font-size: 20px;
}

.chart-panel .tab-group button {
  padding: 8px 13px;
  font-size: 13px;
}

.chart-box-large {
  height: 220px;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 112px 112px;
  gap: 12px;
}

.center-panel > .planning-effect-panel .effect-row span,
.center-panel > .planning-effect-panel .effect-row strong {
  font-size: 13px;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1.12fr) minmax(250px, 0.88fr);
  }

  .map-grid {
    height: 540px;
    min-height: 540px;
  }

  .right-panel > .panel:first-child {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .right-panel > .panel:first-child .metric-card:nth-of-type(odd) {
    border-right: 1px solid rgba(30, 100, 200, 0.1);
  }

  .right-panel > .panel:first-child .metric-card:nth-of-type(even) {
    border-right: 0;
  }
}

@media (max-width: 760px) {
  .dashboard-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'history'
      'map'
      'metrics'
      'radar'
      'planning'
      'chart'
      'decision';
  }

  .left-panel {
    position: static;
    max-height: none;
    overflow: visible;
  }

  .map-grid {
    height: 460px;
    min-height: 460px;
  }

  .right-panel > .panel:first-child {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .radar-panel-right,
  .center-panel > .planning-effect-panel,
  .center-panel > .chart-panel,
  .right-panel > .decision-panel {
    border-right: 0;
    border-radius: 14px;
  }

  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 92px 92px;
  }
}

/* Analysis board: one tall metrics area + four aligned analysis zones. */
.dashboard-body {
  grid-template-columns: 238px minmax(180px, 0.56fr) minmax(320px, 1.34fr) minmax(230px, 0.8fr);
  grid-template-rows: 620px minmax(280px, auto) minmax(350px, auto);
  grid-template-areas:
    'history map map map'
    'history metrics chart radar'
    'history metrics planning decision';
  column-gap: 14px;
  row-gap: 14px;
  align-items: stretch;
}

.map-grid {
  grid-area: map;
  width: 100%;
  height: auto;
  min-height: 0;
}

.right-panel > .panel:first-child {
  grid-area: metrics;
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100%;
  padding-bottom: 10px;
  border: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.82);
  box-shadow: 0 5px 18px rgba(30, 80, 150, 0.06);
}

.right-panel > .panel:first-child > .panel-head {
  flex: 0 0 auto;
}

.right-panel > .panel:first-child .metric-card {
  flex: 1 1 0;
  min-height: 0;
  margin: 0 14px;
  padding: 14px 2px;
  border-right: 0;
  border-bottom: 1px solid rgba(30, 100, 200, 0.1);
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-bottom: 0;
}

.right-panel > .panel:first-child .metric-title {
  min-height: 0;
  margin-bottom: 13px;
  font-size: 16px;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 42px minmax(0, 1fr) auto;
  gap: 7px;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: auto;
  justify-self: auto;
  margin-top: 0;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 13px;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 17px;
}

.center-panel > .chart-panel {
  grid-area: chart;
  width: 100%;
  min-width: 0;
  min-height: 0;
  height: 100%;
  margin: 0;
  border: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 5px 18px rgba(30, 80, 150, 0.06);
}

.radar-panel-right {
  grid-area: radar;
  width: 100%;
  min-width: 0;
  min-height: 0;
  height: 100%;
  border: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 5px 18px rgba(30, 80, 150, 0.06);
}

.center-panel > .planning-effect-panel {
  grid-area: planning;
  width: 100%;
  min-width: 0;
  min-height: 0;
  height: 100%;
  margin: 0;
  padding: 0 0 12px;
  border: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 5px 18px rgba(30, 80, 150, 0.06);
}

.right-panel > .decision-panel {
  grid-area: decision;
  width: 100%;
  min-width: 0;
  min-height: 0;
  height: 100%;
  border: 1px solid rgba(30, 100, 200, 0.1);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 5px 18px rgba(30, 80, 150, 0.06);
}

.center-panel > .chart-panel .panel-head,
.radar-panel-right .panel-head,
.center-panel > .planning-effect-panel .panel-head,
.right-panel > .decision-panel .panel-head {
  padding-top: 16px;
  padding-bottom: 11px;
}

.center-panel > .chart-panel .panel-head strong,
.radar-panel-right .panel-head strong,
.center-panel > .planning-effect-panel .panel-head strong,
.right-panel > .decision-panel .panel-head strong {
  font-size: 19px;
}

.center-panel > .chart-panel .chart-box-large {
  flex: 1 1 auto;
  height: auto;
  min-height: 170px;
}

.radar-panel-right .chart-box {
  height: 220px;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 108px 108px;
  gap: 10px;
}

.center-panel > .planning-effect-panel .effect-row span,
.center-panel > .planning-effect-panel .effect-row strong {
  font-size: 12px;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(160px, 0.54fr) minmax(280px, 1.28fr) minmax(210px, 0.78fr);
    grid-template-rows: 540px minmax(270px, auto) minmax(330px, auto);
  }

  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 86px 86px;
    gap: 8px;
  }
}

@media (max-width: 760px) {
  .dashboard-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto;
    grid-template-areas:
      'history'
      'map'
      'metrics'
      'chart'
      'radar'
      'planning'
      'decision';
  }

  .map-grid {
    height: 460px;
    min-height: 460px;
  }

  .right-panel > .panel:first-child {
    height: auto;
  }

  .right-panel > .panel:first-child .metric-card {
    flex: 0 0 auto;
    min-height: 118px;
  }

  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 92px 92px;
  }
}

/* Compact, contained analysis panels. */
.dashboard-body {
  column-gap: 10px;
  row-gap: 10px;
}

.right-panel > .panel:first-child,
.center-panel > .chart-panel,
.radar-panel-right,
.center-panel > .planning-effect-panel,
.right-panel > .decision-panel {
  box-sizing: border-box;
  overflow: hidden;
}

.radar-panel-right .chart-box {
  box-sizing: border-box;
  height: 220px;
  margin: 0 12px 12px;
  border: 1px solid rgba(30, 100, 200, 0.12);
  border-radius: 12px;
  background: rgba(248, 251, 255, 0.72);
}

.center-panel > .planning-effect-panel {
  padding-bottom: 8px;
}

.center-panel > .planning-effect-panel .panel-head {
  padding-top: 11px;
  padding-bottom: 7px;
}

.center-panel > .planning-effect-panel .panel-head strong {
  font-size: 18px;
}

.center-panel > .planning-effect-panel .effect-columns,
.center-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 96px 96px;
  gap: 8px;
}

.center-panel > .planning-effect-panel .effect-columns-head {
  padding-bottom: 4px;
  font-size: 11px;
}

.center-panel > .planning-effect-panel .effect-columns-head b {
  font-size: 12px;
}

.center-panel > .planning-effect-panel .effect-group {
  margin-bottom: 5px;
  padding-top: 5px;
  padding-bottom: 5px;
}

.center-panel > .planning-effect-panel .effect-group h4 {
  margin-bottom: 3px;
  font-size: 13px;
}

.center-panel > .planning-effect-panel .effect-row {
  min-height: 24px;
}

.center-panel > .planning-effect-panel .effect-row span,
.center-panel > .planning-effect-panel .effect-row strong {
  font-size: 11px;
  line-height: 1.25;
}

.center-panel > .planning-effect-panel .effect-note {
  margin-top: 4px;
  font-size: 10px;
  line-height: 1.3;
}

@media (max-width: 1180px) {
  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 78px 78px;
    gap: 6px;
  }
}

@media (max-width: 760px) {
  .center-panel > .planning-effect-panel .effect-columns,
  .center-panel > .planning-effect-panel .effect-row {
    grid-template-columns: minmax(0, 1fr) 88px 88px;
  }
}

/* Soften the analysis board so adjacent regions read as one workspace. */
.right-panel > .panel:first-child,
.center-panel > .chart-panel,
.radar-panel-right,
.center-panel > .planning-effect-panel,
.right-panel > .decision-panel {
  border-color: rgba(71, 119, 170, 0.13);
  background: linear-gradient(180deg, rgba(241, 247, 252, 0.72), rgba(235, 243, 249, 0.58));
  box-shadow: none;
}

.right-panel > .panel:first-child .metric-card,
.center-panel > .planning-effect-panel .effect-group {
  border-color: rgba(71, 119, 170, 0.11);
}

.radar-panel-right .chart-box {
  border-color: rgba(71, 119, 170, 0.12);
  background: rgba(246, 250, 253, 0.56);
}

/* Restore the original three-column cockpit layout. */
.dashboard-body {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr) 300px;
  grid-template-rows: none;
  grid-template-areas: none;
  align-items: start;
  gap: 14px;
  min-height: calc(100vh - 108px);
}

.left-panel,
.right-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: calc(100vh - 122px);
  max-height: calc(100vh - 122px);
  overflow-y: auto;
  padding: 0;
  background: transparent;
}

.left-panel {
  position: static;
  padding-right: 4px;
}

.center-panel {
  display: grid;
  grid-template-rows: minmax(620px, auto) minmax(220px, auto) auto;
  gap: 12px;
  min-width: 0;
  min-height: calc(100vh - 122px);
  height: auto;
  padding: 0;
  border-right: 0;
}

.map-grid {
  grid-area: auto;
  width: 100%;
  height: 620px;
  min-height: 620px;
}

.map-panel-head {
  position: relative;
  top: auto;
  right: auto;
  left: auto;
  z-index: auto;
  min-height: 58px;
  padding: 10px 14px 8px;
  border: 0;
  border-radius: 0;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.96), rgba(255, 255, 255, 0.55));
  box-shadow: none;
  backdrop-filter: none;
}

.map-box {
  height: auto;
  margin: 0 8px 8px;
  border: 1px solid rgba(30, 100, 200, 0.08);
  border-radius: 12px;
}

.center-panel > .chart-panel,
.center-panel > .planning-effect-panel {
  grid-area: auto;
  width: auto;
  height: auto;
  min-width: 0;
  min-height: 0;
  margin: 0;
}

.center-panel > .chart-panel {
  min-height: 220px;
}

.center-panel > .planning-effect-panel {
  min-height: 300px;
}

.right-panel > .panel:first-child {
  display: block;
  height: auto;
  min-height: 0;
  padding-bottom: 10px;
}

.right-panel > .panel:first-child .metric-card {
  display: block;
  min-height: 0;
  margin: 0 16px;
  padding: 13px 0;
  border-right: 0;
  border-bottom: 1px solid rgba(71, 119, 170, 0.11);
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-bottom: 0;
}

.right-panel > .panel:first-child .metric-title {
  min-height: 0;
  margin-bottom: 10px;
  font-size: 14px;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 42px minmax(0, 1fr) auto;
  gap: 8px;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: auto;
  justify-self: auto;
  margin-top: 0;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 11px;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 16px;
}

.radar-panel-right,
.right-panel > .decision-panel {
  grid-area: auto;
  width: auto;
  height: auto;
  min-width: 0;
  min-height: 360px;
}

.radar-panel-right .chart-box {
  height: 235px;
  margin: 0;
  border: 1px solid rgba(71, 119, 170, 0.12);
  border-radius: 12px;
  background: rgba(246, 250, 253, 0.56);
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1fr) 260px;
  }

  .map-grid {
    height: 540px;
    min-height: 540px;
  }

  .center-panel {
    grid-template-rows: minmax(540px, auto) minmax(210px, auto) auto;
  }
}

@media (max-width: 760px) {
  .dashboard-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: none;
  }

  .left-panel,
  .right-panel {
    height: auto;
    max-height: none;
    overflow: visible;
  }

  .center-panel {
    grid-template-rows: 460px minmax(220px, auto) auto;
  }

  .map-grid {
    height: 460px;
    min-height: 460px;
  }
}

/* Recovery baseline: the confirmed three-column comparison cockpit. */
.dashboard-body {
  display: grid !important;
  grid-template-columns: 260px minmax(0, 1fr) 300px !important;
  grid-template-rows: none !important;
  grid-template-areas: none !important;
  align-items: start !important;
  gap: 14px !important;
  min-height: calc(100vh - 108px) !important;
}

.left-panel,
.right-panel {
  display: flex !important;
  flex-direction: column !important;
  gap: 12px !important;
  height: calc(100vh - 122px) !important;
  max-height: calc(100vh - 122px) !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  padding: 0 !important;
  background: transparent !important;
  border: 0 !important;
}

.left-panel {
  position: static !important;
}

.center-panel {
  display: grid !important;
  grid-template-rows: minmax(520px, auto) minmax(220px, auto) auto !important;
  gap: 12px !important;
  min-width: 0 !important;
  min-height: calc(100vh - 122px) !important;
  height: auto !important;
  padding: 0 !important;
  border: 0 !important;
  background: transparent !important;
}

.map-grid {
  grid-area: auto !important;
  width: 100% !important;
  height: 520px !important;
  min-height: 520px !important;
  padding: 0 !important;
  margin: 0 !important;
}

.map-compare {
  height: 100% !important;
  border: 1px solid rgba(30, 100, 200, 0.1) !important;
  border-radius: 18px !important;
  box-shadow: 0 8px 28px rgba(30, 80, 150, 0.07) !important;
}

.map-panel-head {
  position: relative !important;
  top: auto !important;
  right: auto !important;
  left: auto !important;
  z-index: auto !important;
  min-height: 58px !important;
  padding: 10px 14px 8px !important;
  border: 0 !important;
  border-radius: 0 !important;
  pointer-events: auto !important;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.96), rgba(255, 255, 255, 0.55)) !important;
  box-shadow: none !important;
  backdrop-filter: none !important;
}

.map-box {
  flex: 1 1 auto !important;
  height: auto !important;
  min-height: 0 !important;
  margin: 0 8px 8px !important;
  border: 1px solid rgba(30, 100, 200, 0.08) !important;
  border-radius: 12px !important;
}

.center-panel > .chart-panel,
.center-panel > .planning-effect-panel {
  grid-area: auto !important;
  width: auto !important;
  height: auto !important;
  min-width: 0 !important;
  margin: 0 !important;
  border-radius: 18px !important;
  box-shadow: 0 8px 28px rgba(30, 80, 150, 0.07) !important;
}

.center-panel > .chart-panel {
  min-height: 220px !important;
}

.center-panel > .planning-effect-panel {
  min-height: 300px !important;
}

.right-panel > .panel {
  flex: 0 0 auto !important;
  width: auto !important;
  height: auto !important;
  min-height: 0 !important;
  margin: 0 !important;
  border-radius: 18px !important;
  box-shadow: 0 8px 28px rgba(30, 80, 150, 0.07) !important;
}

.right-panel > .panel:first-child {
  display: block !important;
  padding-bottom: 10px !important;
}

.right-panel > .panel:first-child .metric-card {
  display: block !important;
  min-height: 0 !important;
  margin: 0 16px !important;
  padding: 13px 0 !important;
  border-right: 0 !important;
  border-bottom: 1px solid rgba(30, 100, 200, 0.08) !important;
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-bottom: 0 !important;
}

.right-panel > .panel:first-child .metric-title {
  min-height: 0 !important;
  margin-bottom: 9px !important;
  font-size: 14px !important;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 42px minmax(0, 1fr) auto !important;
  gap: 8px !important;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: auto !important;
  justify-self: auto !important;
  margin-top: 0 !important;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 11px !important;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 16px !important;
}

.radar-panel-right,
.right-panel > .decision-panel {
  grid-area: auto !important;
  width: auto !important;
  height: auto !important;
  min-height: 360px !important;
}

.radar-panel-right .chart-box {
  height: 235px !important;
  margin: 0 16px 12px !important;
  border: 1px solid rgba(30, 100, 200, 0.1) !important;
  border-radius: 12px !important;
}

.chart-box-large {
  height: 180px !important;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1fr) 260px !important;
  }

  .map-grid {
    height: 500px !important;
    min-height: 500px !important;
  }

  .center-panel {
    grid-template-rows: minmax(500px, auto) minmax(210px, auto) auto !important;
  }
}

@media (max-width: 760px) {
  .dashboard-body {
    grid-template-columns: minmax(0, 1fr) !important;
    grid-template-areas: none !important;
  }

  .left-panel,
  .right-panel {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
  }

  .center-panel {
    grid-template-rows: 460px minmax(220px, auto) auto !important;
  }

  .map-grid {
    height: 460px !important;
    min-height: 460px !important;
  }
}

/* Final cockpit layout: left solutions, central maps, right metrics, bottom charts. */
:global(html),
:global(body),
:global(#app) {
  width: 100% !important;
  height: 100% !important;
  margin: 0 !important;
  overflow: hidden !important;
}

.comparison-dashboard {
  height: 100vh !important;
  min-height: 0 !important;
  overflow: hidden !important;
  padding: 10px !important;
  box-sizing: border-box !important;
}

.dashboard-header {
  flex: 0 0 78px !important;
  height: 78px !important;
  min-height: 0 !important;
  grid-template-columns: 270px minmax(0, 1fr) 190px !important;
  gap: 10px !important;
}

.dashboard-header > div,
.panel {
  box-sizing: border-box !important;
  border: 1px solid #d8e5f3 !important;
  border-radius: 14px !important;
  box-shadow: 0 4px 16px rgba(30, 80, 150, 0.06) !important;
  background: rgba(255, 255, 255, 0.94) !important;
}

.dashboard-header > div {
  min-width: 0 !important;
}

.header-title,
.header-recommendation {
  padding: 9px 16px !important;
}

.header-title span,
.header-recommendation span {
  font-size: 11px !important;
}

.header-title strong {
  margin-top: 3px !important;
  font-size: 21px !important;
  white-space: nowrap !important;
}

.header-schemes {
  gap: 8px !important;
  padding: 7px 10px !important;
}

.scheme-chip {
  padding: 7px 10px !important;
  border-left-width: 3px !important;
  border-radius: 9px !important;
  overflow: hidden !important;
}

.scheme-chip span,
.scheme-chip strong,
.scheme-chip em {
  white-space: nowrap !important;
  overflow: hidden !important;
  text-overflow: ellipsis !important;
}

.scheme-chip span,
.scheme-chip em {
  font-size: 10px !important;
}

.scheme-chip strong {
  margin: 2px 0 !important;
  font-size: 15px !important;
}

.scheme-vs {
  font-size: 18px !important;
}

.header-recommendation {
  align-items: flex-end !important;
  text-align: right !important;
}

.header-recommendation strong {
  font-size: 16px !important;
  white-space: nowrap !important;
}

.dashboard-body {
  flex: 1 1 auto !important;
  display: grid !important;
  box-sizing: border-box !important;
  grid-template-columns: 250px minmax(0, 1fr) 320px !important;
  grid-template-rows: minmax(0, 1fr) 220px !important;
  grid-template-areas:
    'left center right'
    'bottom bottom bottom' !important;
  gap: 10px !important;
  width: 100% !important;
  height: auto !important;
  min-height: 0 !important;
  max-height: none !important;
  padding-top: 10px !important;
  overflow: hidden !important;
}

.left-panel,
.center-panel,
.right-panel,
.bottom-analysis-panel {
  min-width: 0 !important;
  min-height: 0 !important;
}

.left-panel {
  grid-area: left !important;
  display: flex !important;
  flex-direction: column !important;
  gap: 8px !important;
  height: 100% !important;
  max-height: none !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
}

.center-panel {
  grid-area: center !important;
  display: grid !important;
  grid-template-rows: minmax(0, 1fr) !important;
  gap: 0 !important;
  height: 100% !important;
  min-height: 0 !important;
  padding: 0 !important;
  overflow: hidden !important;
}

.right-panel {
  grid-area: right !important;
  display: flex !important;
  flex-direction: column !important;
  gap: 8px !important;
  height: 100% !important;
  max-height: none !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
}

.bottom-analysis-panel {
  grid-area: bottom !important;
  display: flex !important;
  flex-direction: column !important;
  height: 220px !important;
  min-height: 0 !important;
  overflow: hidden !important;
  margin: 0 !important;
}

.left-panel > .panel:first-child {
  display: flex !important;
  flex: 1 1 auto !important;
  flex-direction: column !important;
  min-height: 0 !important;
  overflow: hidden !important;
  margin: 0 !important;
}

.left-panel .scheme-list {
  flex: 1 1 auto !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
}

.left-panel .scheme-option {
  min-height: 0 !important;
  padding: 11px 6px !important;
  border-radius: 9px !important;
}

.left-panel .scheme-option-copy {
  gap: 3px !important;
  padding-right: 62px !important;
}

.left-panel .scheme-option-copy strong {
  font-size: 13px !important;
}

.left-panel .scheme-option-copy span,
.left-panel .scheme-option-copy small,
.left-panel .scheme-metrics span {
  font-size: 10px !important;
  line-height: 1.35 !important;
}

.left-panel .decision-summary {
  margin: 3px 0 !important;
  padding: 4px 6px !important;
}

.left-panel .scheme-score {
  top: 42px !important;
  right: 7px !important;
  min-width: 46px !important;
}

.left-panel .scheme-score b {
  font-size: 23px !important;
}

.left-panel .delete-scheme-btn {
  top: 8px !important;
  right: 6px !important;
  padding: 3px 6px !important;
  font-size: 10px !important;
}

.radar-panel-left {
  flex: 0 0 258px !important;
  min-height: 258px !important;
  overflow: hidden !important;
  margin: 0 !important;
}

.radar-panel-left .panel-head {
  padding: 10px 12px 6px !important;
}

.radar-panel-left .panel-head strong {
  font-size: 16px !important;
}

.radar-panel-left .score-strip {
  gap: 6px !important;
  padding: 0 12px 6px !important;
}

.radar-panel-left .score-pill {
  padding: 6px 7px !important;
}

.radar-panel-left .score-pill span {
  font-size: 9px !important;
}

.radar-panel-left .score-pill strong {
  font-size: 17px !important;
}

.radar-panel-left .evaluation-weights {
  gap: 4px !important;
  padding: 0 12px !important;
}

.radar-panel-left .evaluation-weights span {
  padding: 2px 5px !important;
  font-size: 8px !important;
}

.radar-panel-left .chart-box {
  height: 155px !important;
  margin: 0 6px !important;
}

.map-grid {
  grid-area: auto !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  padding: 0 !important;
  margin: 0 !important;
}

.map-compare {
  width: 100% !important;
  height: 100% !important;
  border: 1px solid #d8e5f3 !important;
  border-radius: 14px !important;
  box-shadow: none !important;
}

.map-panel-head {
  position: relative !important;
  top: auto !important;
  right: auto !important;
  left: auto !important;
  z-index: auto !important;
  min-height: 40px !important;
  padding: 6px 10px !important;
  border: 0 !important;
  border-radius: 0 !important;
  pointer-events: auto !important;
  background: rgba(255, 255, 255, 0.92) !important;
  box-shadow: none !important;
}

.map-panel-head span {
  font-size: 10px !important;
}

.map-panel-head strong {
  font-size: 14px !important;
}

.map-panel-head em {
  font-size: 9px !important;
}

.map-box {
  flex: 1 1 auto !important;
  min-height: 0 !important;
  height: auto !important;
  margin: 0 5px 5px !important;
  border: 1px solid rgba(30, 100, 200, 0.08) !important;
  border-radius: 10px !important;
}

.map-unified-legend {
  position: absolute !important;
  right: 50% !important;
  bottom: 9px !important;
  z-index: 24 !important;
  display: flex !important;
  align-items: center !important;
  gap: 12px !important;
  transform: translateX(50%) !important;
  padding: 6px 10px !important;
  border: 1px solid rgba(30, 100, 200, 0.12) !important;
  border-radius: 999px !important;
  color: var(--muted) !important;
  background: rgba(255, 255, 255, 0.88) !important;
  box-shadow: 0 4px 12px rgba(30, 80, 150, 0.1) !important;
  backdrop-filter: blur(8px) !important;
  pointer-events: none !important;
  white-space: nowrap !important;
}

.map-unified-legend .legend-item {
  gap: 5px !important;
  font-size: 10px !important;
  white-space: nowrap !important;
}

.map-unified-legend .legend-dot,
.map-unified-legend .legend-ring {
  width: 9px !important;
  height: 9px !important;
}

.map-divider {
  z-index: 30 !important;
}

.right-panel > .panel:first-child {
  flex: 0 0 auto !important;
  display: block !important;
  min-height: 0 !important;
  margin: 0 !important;
  overflow: visible !important;
}

.right-panel > .panel:first-child .metric-card {
  display: block !important;
  min-height: 0 !important;
  margin: 0 14px !important;
  padding: 10px 0 !important;
  border-right: 0 !important;
  border-bottom: 1px solid rgba(30, 100, 200, 0.08) !important;
}

.right-panel > .panel:first-child .metric-card:last-child {
  border-bottom: 0 !important;
}

.right-panel > .panel:first-child .metric-title {
  margin-bottom: 8px !important;
  font-size: 14px !important;
}

.right-panel > .panel:first-child .metric-row {
  grid-template-columns: 42px minmax(0, 1fr) auto !important;
  gap: 7px !important;
}

.right-panel > .panel:first-child .metric-row strong {
  grid-column: auto !important;
  justify-self: auto !important;
  margin-top: 0 !important;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 11px !important;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 16px !important;
}

.right-panel > .planning-effect-panel,
.right-panel > .decision-panel {
  flex: 0 0 auto !important;
  min-height: 0 !important;
  margin: 0 !important;
  overflow: hidden !important;
}

.right-panel > .planning-effect-panel {
  max-height: 280px !important;
}

.right-panel > .decision-panel {
  min-height: 160px !important;
}

.right-panel > .planning-effect-panel .panel-head,
.right-panel > .decision-panel .panel-head {
  padding: 10px 12px 6px !important;
}

.right-panel > .planning-effect-panel .panel-head strong,
.right-panel > .decision-panel .panel-head strong {
  font-size: 16px !important;
}

.right-panel > .planning-effect-panel .effect-columns,
.right-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 72px 72px !important;
  gap: 6px !important;
}

.right-panel > .planning-effect-panel .effect-columns,
.right-panel > .planning-effect-panel .effect-group {
  margin-right: 12px !important;
  margin-left: 12px !important;
}

.right-panel > .planning-effect-panel .effect-group {
  padding-top: 5px !important;
  padding-bottom: 4px !important;
}

.right-panel > .planning-effect-panel .effect-group h4 {
  margin-bottom: 3px !important;
  font-size: 12px !important;
}

.right-panel > .planning-effect-panel .effect-row {
  min-height: 22px !important;
}

.right-panel > .planning-effect-panel .effect-row span,
.right-panel > .planning-effect-panel .effect-row strong {
  font-size: 10px !important;
}

.right-panel > .planning-effect-panel .effect-note {
  margin-top: 3px !important;
  font-size: 9px !important;
}

.bottom-analysis-panel .panel-head {
  flex: 0 0 auto !important;
  padding: 8px 12px 5px !important;
}

.bottom-analysis-panel .panel-head strong {
  font-size: 17px !important;
}

.bottom-analysis-panel .tab-group {
  flex-wrap: nowrap !important;
  gap: 5px !important;
  overflow: hidden !important;
}

.bottom-analysis-panel .tab-group button {
  flex: 0 0 auto !important;
  padding: 6px 9px !important;
  font-size: 10px !important;
  white-space: nowrap !important;
}

.bottom-analysis-panel .chart-box-large,
.bottom-analysis-panel .summary-pane {
  flex: 1 1 auto !important;
  min-height: 0 !important;
  height: auto !important;
}

.bottom-analysis-panel .chart-box-large {
  padding: 0 8px 4px !important;
}

@media (max-width: 1180px) {
  .dashboard-header {
    grid-template-columns: 240px minmax(0, 1fr) 165px !important;
  }

  .dashboard-body {
    grid-template-columns: 220px minmax(0, 1fr) 270px !important;
    grid-template-rows: minmax(0, 1fr) 200px !important;
  }

  .bottom-analysis-panel {
    height: 200px !important;
  }

  .radar-panel-left {
    flex-basis: 238px !important;
    min-height: 238px !important;
  }

  .radar-panel-left .chart-box {
    height: 135px !important;
  }
}

@media (max-width: 900px) {
  .dashboard-header {
    grid-template-columns: 220px minmax(0, 1fr) 145px !important;
  }

  .dashboard-body {
    grid-template-columns: 205px minmax(0, 1fr) 245px !important;
  }

  .header-title strong {
    font-size: 18px !important;
  }

  .scheme-chip strong {
    font-size: 13px !important;
  }
}

/* Keep the left column exclusively for saved schemes. */
.dashboard-body {
  grid-template-rows: minmax(0, 1fr) 220px !important;
  grid-template-areas:
    'left center right'
    'left bottom right' !important;
}

.left-panel {
  grid-area: left !important;
  height: 100% !important;
  max-height: none !important;
}

.left-panel > .panel:first-child {
  flex: 1 1 auto !important;
  min-height: 0 !important;
}

.left-panel .scheme-option {
  min-height: 166px !important;
  padding-top: 15px !important;
  padding-bottom: 15px !important;
}

.left-panel .scheme-option-copy {
  padding-right: 64px !important;
}

.center-panel {
  grid-area: center !important;
}

.right-panel {
  grid-area: right !important;
  height: 100% !important;
  max-height: none !important;
}

.bottom-analysis-panel {
  grid-area: bottom !important;
  width: 100% !important;
  height: 220px !important;
  min-height: 0 !important;
}

.map-floating-legend {
  position: absolute !important;
  bottom: 12px !important;
  z-index: 24 !important;
  display: flex !important;
  flex-direction: column !important;
  align-items: flex-start !important;
  gap: 5px !important;
  padding: 8px 10px !important;
  border: 1px solid rgba(30, 100, 200, 0.12) !important;
  border-radius: 10px !important;
  color: var(--muted) !important;
  background: rgba(255, 255, 255, 0.88) !important;
  box-shadow: 0 4px 12px rgba(30, 80, 150, 0.1) !important;
  backdrop-filter: blur(8px) !important;
  pointer-events: none !important;
  white-space: nowrap !important;
}

.map-floating-legend-a {
  left: 12px !important;
  right: auto !important;
}

.map-floating-legend-b {
  right: 12px !important;
  left: auto !important;
}

.map-floating-legend strong {
  color: var(--ink) !important;
  font-size: 10px !important;
}

.map-floating-legend .legend-item {
  gap: 5px !important;
  font-size: 10px !important;
  white-space: nowrap !important;
}

.map-floating-legend .legend-dot,
.map-floating-legend .legend-ring {
  width: 9px !important;
  height: 9px !important;
}

.radar-panel-right {
  flex: 0 0 auto !important;
  min-height: 250px !important;
  max-height: 290px !important;
  overflow: hidden !important;
}

.radar-panel-right .panel-head {
  padding: 10px 12px 6px !important;
}

.radar-panel-right .panel-head strong {
  font-size: 16px !important;
}

.radar-panel-right .score-strip {
  gap: 6px !important;
  padding: 0 12px 6px !important;
}

.radar-panel-right .score-pill {
  padding: 6px 7px !important;
}

.radar-panel-right .score-pill span {
  font-size: 9px !important;
}

.radar-panel-right .score-pill strong {
  font-size: 17px !important;
}

.radar-panel-right .evaluation-weights {
  gap: 4px !important;
  padding: 0 12px !important;
}

.radar-panel-right .evaluation-weights span {
  padding: 2px 5px !important;
  font-size: 8px !important;
}

.radar-panel-right .chart-box {
  height: 155px !important;
  margin: 0 6px !important;
  border: 1px solid rgba(30, 100, 200, 0.1) !important;
  border-radius: 12px !important;
  background: rgba(246, 250, 253, 0.56) !important;
}

@media (max-width: 1180px) {
  .dashboard-body {
    grid-template-rows: minmax(0, 1fr) 200px !important;
  }

  .bottom-analysis-panel {
    height: 200px !important;
  }

  .left-panel .scheme-option {
    min-height: 150px !important;
  }
}

/* Improve readability of the saved-scheme and planning-effect panels. */
.left-panel > .panel:first-child .panel-head {
  padding: 14px 12px 10px !important;
}

.left-panel > .panel:first-child .panel-head span {
  font-size: 14px !important;
}

.left-panel > .panel:first-child .panel-head strong {
  font-size: 21px !important;
}

.left-panel > .panel:first-child .panel-head em {
  font-size: 13px !important;
}

.left-panel .scheme-option {
  min-height: 210px !important;
  padding: 17px 8px !important;
}

.left-panel .scheme-option-copy {
  gap: 5px !important;
  padding-right: 72px !important;
}

.left-panel .scheme-option-copy strong {
  font-size: 16px !important;
  line-height: 1.28 !important;
}

.left-panel .scheme-option-copy span {
  font-size: 14px !important;
  line-height: 1.35 !important;
}

.left-panel .decision-summary {
  margin: 5px 0 !important;
  padding: 6px 8px !important;
}

.left-panel .decision-summary-head span,
.left-panel .decision-summary-head b {
  font-size: 12px !important;
  line-height: 1.35 !important;
}

.left-panel .decision-summary small {
  font-size: 12px !important;
  line-height: 1.42 !important;
}

.left-panel .scheme-metrics span,
.left-panel .scheme-metrics .scheme-cost-line {
  font-size: 12px !important;
  line-height: 1.45 !important;
}

.left-panel .scheme-score {
  top: 48px !important;
  right: 8px !important;
  min-width: 54px !important;
}

.left-panel .scheme-score b {
  font-size: 29px !important;
  line-height: 1.05 !important;
}

.left-panel .scheme-score small {
  font-size: 12px !important;
}

.left-panel .delete-scheme-btn {
  top: 10px !important;
  right: 8px !important;
  padding: 5px 8px !important;
  font-size: 12px !important;
}

.right-panel > .planning-effect-panel {
  max-height: 360px !important;
  min-height: 330px !important;
}

.right-panel > .planning-effect-panel .panel-head {
  padding: 13px 14px 8px !important;
}

.right-panel > .planning-effect-panel .panel-head span {
  font-size: 14px !important;
}

.right-panel > .planning-effect-panel .panel-head strong {
  font-size: 20px !important;
}

.right-panel > .planning-effect-panel .effect-columns,
.right-panel > .planning-effect-panel .effect-row {
  grid-template-columns: minmax(0, 1fr) 80px 80px !important;
  gap: 7px !important;
}

.right-panel > .planning-effect-panel .effect-columns,
.right-panel > .planning-effect-panel .effect-group {
  margin-right: 14px !important;
  margin-left: 14px !important;
}

.right-panel > .planning-effect-panel .effect-columns {
  min-height: 29px !important;
}

.right-panel > .planning-effect-panel .effect-columns span,
.right-panel > .planning-effect-panel .effect-columns b {
  font-size: 13px !important;
}

.right-panel > .planning-effect-panel .effect-group {
  padding-top: 8px !important;
  padding-bottom: 7px !important;
}

.right-panel > .planning-effect-panel .effect-group h4 {
  margin-bottom: 6px !important;
  font-size: 16px !important;
}

.right-panel > .planning-effect-panel .effect-row {
  min-height: 29px !important;
}

.right-panel > .planning-effect-panel .effect-row span,
.right-panel > .planning-effect-panel .effect-row strong {
  font-size: 12px !important;
  line-height: 1.35 !important;
}

.right-panel > .planning-effect-panel .effect-row strong {
  white-space: nowrap !important;
}

.right-panel > .planning-effect-panel .effect-note {
  margin-top: 6px !important;
  font-size: 11px !important;
  line-height: 1.4 !important;
}

/* Keep the radar panel focused on the chart and its built-in labels. */
.radar-panel-right {
  min-height: 238px !important;
  max-height: 270px !important;
  padding-bottom: 8px !important;
}

.radar-panel-right .panel-head {
  padding: 10px 12px 4px !important;
}

.radar-panel-right .panel-head span {
  font-size: 13px !important;
}

.radar-panel-right .panel-head strong {
  font-size: 19px !important;
}

.radar-panel-right .chart-box {
  height: 205px !important;
  margin: 0 4px !important;
  border: 0 !important;
  background: transparent !important;
}

/* Use the same Chinese UI font for labels, English abbreviations and numbers. */
.right-panel > .planning-effect-panel,
.right-panel > .planning-effect-panel * {
  font-family: "Microsoft YaHei", "Noto Sans SC", sans-serif !important;
  font-variant-numeric: normal !important;
}

.right-panel > .planning-effect-panel .effect-columns span,
.right-panel > .planning-effect-panel .effect-columns b,
.right-panel > .planning-effect-panel .effect-row span {
  font-size: 13px !important;
  line-height: 1.4 !important;
}

.right-panel > .planning-effect-panel .effect-columns b,
.right-panel > .planning-effect-panel .effect-row strong {
  font-weight: 700 !important;
  letter-spacing: 0 !important;
}

.right-panel > .planning-effect-panel .effect-row strong {
  font-size: 13px !important;
  line-height: 1.4 !important;
}

.right-panel > .planning-effect-panel .effect-group h4 {
  font-family: "Microsoft YaHei", "Noto Sans SC", sans-serif !important;
  font-size: 17px !important;
  font-weight: 700 !important;
}

.right-panel > .planning-effect-panel .effect-note {
  font-family: "Microsoft YaHei", "Noto Sans SC", sans-serif !important;
  font-size: 11px !important;
}

/* Let the right analysis column scroll instead of clipping service-efficiency rows. */
.right-panel > .planning-effect-panel {
  height: auto !important;
  min-height: 0 !important;
  max-height: none !important;
  overflow: visible !important;
  flex: 0 0 auto !important;
}

/* Keep the right-side section headings visually consistent. */
.right-panel > .panel:first-child .panel-head,
.right-panel > .planning-effect-panel .panel-head,
.right-panel > .decision-panel .panel-head {
  padding: 13px 14px 8px !important;
}

.right-panel > .panel:first-child .panel-head span,
.right-panel > .planning-effect-panel .panel-head span,
.right-panel > .decision-panel .panel-head span {
  font-size: 14px !important;
  line-height: 1.35 !important;
}

.right-panel > .panel:first-child .panel-head strong,
.right-panel > .planning-effect-panel .panel-head strong,
.right-panel > .decision-panel .panel-head strong {
  color: var(--ink) !important;
  font-size: 20px !important;
  line-height: 1.2 !important;
}

.right-panel > .decision-panel .panel-head strong {
  max-width: none !important;
  overflow: visible !important;
  text-overflow: clip !important;
  white-space: normal !important;
}

.decision-recommendation {
  margin: 2px 14px 10px !important;
  padding: 11px 13px !important;
  border-left: 3px solid var(--blue) !important;
  border-radius: 9px !important;
  color: var(--blue) !important;
  background: rgba(37, 99, 235, 0.07) !important;
  font-size: 15px !important;
  font-weight: 700 !important;
  line-height: 1.45 !important;
}

.right-panel > .decision-panel .recommendation-reasons {
  gap: 8px !important;
  padding: 0 14px !important;
}

.right-panel > .decision-panel .recommendation-reason {
  gap: 7px !important;
  font-size: 13px !important;
  font-weight: 600 !important;
  line-height: 1.5 !important;
}

.right-panel > .decision-panel .recommendation-reason i {
  flex-basis: 18px !important;
  width: 18px !important;
  height: auto !important;
  border-radius: 0 !important;
  color: var(--blue) !important;
  background: transparent !important;
  font-size: 14px !important;
  font-style: normal !important;
  font-weight: 800 !important;
}

.right-panel > .decision-panel .decision-note {
  margin: 10px 14px 0 !important;
  font-size: 11px !important;
  line-height: 1.45 !important;
}

/* Match the bottom analysis heading with the other dashboard sections. */
.bottom-analysis-panel .panel-head {
  padding: 13px 14px 8px !important;
}

.bottom-analysis-panel .panel-head span {
  font-size: 14px !important;
  line-height: 1.35 !important;
}

.bottom-analysis-panel .panel-head strong {
  color: var(--ink) !important;
  font-size: 20px !important;
  line-height: 1.2 !important;
}

.bottom-analysis-panel .tab-group {
  gap: 7px !important;
}

.bottom-analysis-panel .tab-group button {
  padding: 7px 11px !important;
  font-size: 12px !important;
  line-height: 1.35 !important;
}

.bottom-analysis-panel .summary-pane {
  padding: 8px 14px !important;
  font-size: 13px !important;
  line-height: 1.6 !important;
}

.right-panel > .panel:first-child .metric-title {
  font-size: 15px !important;
}

.right-panel > .panel:first-child .metric-row span,
.right-panel > .panel:first-child .metric-values span {
  font-size: 12px !important;
}

.right-panel > .panel:first-child .metric-row strong,
.right-panel > .panel:first-child .metric-values strong {
  font-size: 17px !important;
}

/* Align the header columns with the three main dashboard columns below. */
.dashboard-header {
  grid-template-columns: 250px minmax(0, 1fr) 320px !important;
  gap: 10px !important;
}

@media (max-width: 1180px) {
  .dashboard-header {
    grid-template-columns: 220px minmax(0, 1fr) 270px !important;
  }
}

@media (max-width: 900px) {
  .dashboard-header {
    grid-template-columns: 205px minmax(0, 1fr) 245px !important;
  }
}

/* Make both map legends easier to read without changing their positions. */
.map-floating-legend {
  gap: 6px !important;
  padding: 9px 11px !important;
}

.map-floating-legend strong {
  font-size: 12px !important;
}

.map-floating-legend .legend-item {
  font-size: 12px !important;
  line-height: 1.35 !important;
}

.map-floating-legend .legend-dot,
.map-floating-legend .legend-ring {
  width: 10px !important;
  height: 10px !important;
}

/* Give each saved scheme enough vertical room for its full decision summary. */
.left-panel .scheme-list {
  gap: 8px !important;
  padding-bottom: 14px !important;
}

.left-panel .scheme-option {
  flex: 0 0 auto !important;
  min-height: 245px !important;
  height: auto !important;
  padding: 17px 8px 18px !important;
  overflow: visible !important;
}

.left-panel .scheme-option-copy {
  min-height: 0 !important;
  padding-right: 88px !important;
  overflow: visible !important;
}

.left-panel .scheme-option-copy strong,
.left-panel .scheme-option-copy small {
  overflow: visible !important;
  text-overflow: clip !important;
}

.left-panel .scheme-option-copy > span {
  display: block !important;
  min-width: 0 !important;
  overflow: hidden !important;
  text-overflow: ellipsis !important;
  white-space: nowrap !important;
}

.left-panel .scheme-score {
  top: 48px !important;
  right: 8px !important;
  width: 72px !important;
  min-width: 72px !important;
  white-space: nowrap !important;
}

.left-panel .scheme-score b {
  font-size: 28px !important;
}

.left-panel .scheme-metrics {
  margin-top: 8px !important;
  overflow: visible !important;
}

/* Final dark workspace pass. These rules intentionally come last because
   the component contains several historical recovery rules with !important. */
.comparison-dashboard .dashboard-header > div,
.comparison-dashboard .panel {
  border-color: var(--workspace-line) !important;
  border-radius: 5px !important;
  background: var(--workspace-surface) !important;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.17) !important;
}

.comparison-dashboard .header-title strong,
.comparison-dashboard .panel-head strong,
.comparison-dashboard .metric-title,
.comparison-dashboard .effect-group h4,
.comparison-dashboard .decision-recommendation {
  color: var(--workspace-text) !important;
}

.comparison-dashboard .header-title span,
.comparison-dashboard .header-recommendation span,
.comparison-dashboard .panel-head span,
.comparison-dashboard .panel-head em,
.comparison-dashboard .metric-row span,
.comparison-dashboard .metric-values span,
.comparison-dashboard .effect-row span,
.comparison-dashboard .effect-note,
.comparison-dashboard .decision-note,
.comparison-dashboard .empty-state {
  color: var(--workspace-text-soft) !important;
}

.comparison-dashboard .scheme-chip,
.comparison-dashboard .scheme-chip-b {
  border-radius: 4px !important;
  background: var(--workspace-accent-soft) !important;
}

.comparison-dashboard .scheme-chip-b {
  background: rgba(69, 185, 158, 0.09) !important;
}

.comparison-dashboard .scheme-option,
.comparison-dashboard .metric-card,
.comparison-dashboard .effect-group,
.comparison-dashboard .decision-summary,
.comparison-dashboard .recommendation-reason,
.comparison-dashboard .decision-note,
.comparison-dashboard .summary-pane,
.comparison-dashboard .score-strip {
  border-color: var(--workspace-line) !important;
  background: var(--workspace-bg-raised) !important;
  color: var(--workspace-text-soft) !important;
}

.comparison-dashboard .scheme-option.active,
.comparison-dashboard .toolbar-btn:hover,
.comparison-dashboard .tab-group button.active {
  border-color: var(--workspace-line-strong) !important;
  background: var(--workspace-accent-soft) !important;
}

.comparison-dashboard .toolbar-btn,
.comparison-dashboard .tab-group button {
  border-color: var(--workspace-line) !important;
  border-radius: 4px !important;
  background: var(--workspace-bg-raised) !important;
  color: var(--workspace-text-soft) !important;
}

.comparison-dashboard .progress-track,
.comparison-dashboard .effect-columns-head {
  border-color: var(--workspace-line) !important;
  background: var(--workspace-surface-raised) !important;
}

.comparison-dashboard .map-compare,
.comparison-dashboard .map-box,
.comparison-dashboard .center-panel {
  border-color: var(--workspace-line) !important;
  background: #dfe5e8 !important;
}

.comparison-dashboard .map-panel-head {
  background: linear-gradient(180deg, rgba(7, 16, 24, 0.94), rgba(7, 16, 24, 0)) !important;
}

.comparison-dashboard .map-floating-legend,
.comparison-dashboard .map-unified-legend {
  border-color: var(--workspace-line-strong) !important;
  border-radius: 4px !important;
  background: rgba(9, 20, 31, 0.92) !important;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22) !important;
  color: var(--workspace-text-soft) !important;
}

.comparison-dashboard .map-floating-legend strong,
.comparison-dashboard .map-unified-legend strong {
  color: var(--workspace-text) !important;
}

/* Preserve readable hierarchy in the dark right-side analysis column. */
.comparison-dashboard .right-panel .panel-head span,
.comparison-dashboard .right-panel .metric-row span,
.comparison-dashboard .right-panel .metric-values span,
.comparison-dashboard .right-panel .effect-row span,
.comparison-dashboard .right-panel .effect-note,
.comparison-dashboard .right-panel .decision-note,
.comparison-dashboard .right-panel .recommendation-reason {
  color: #b7c8d2 !important;
}

.comparison-dashboard .right-panel .metric-row strong,
.comparison-dashboard .right-panel .metric-values strong,
.comparison-dashboard .right-panel .effect-row strong {
  color: #66c9f2 !important;
}

.comparison-dashboard .right-panel .metric-row:nth-child(2) strong,
.comparison-dashboard .right-panel .metric-values > div:nth-child(2) strong,
.comparison-dashboard .right-panel .effect-row strong:last-child {
  color: #62d2ad !important;
}

@media (max-width: 760px) {
  .comparison-dashboard {
    height: auto !important;
    min-height: 100vh !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
  }

  .comparison-dashboard .dashboard-header {
    display: flex !important;
    flex: 0 0 auto !important;
    height: auto !important;
    min-height: 0 !important;
    flex-direction: column !important;
  }

  .comparison-dashboard .dashboard-header > div {
    min-height: 66px !important;
  }

  .comparison-dashboard .dashboard-body {
    display: flex !important;
    min-height: 0 !important;
    flex-direction: column !important;
  }

  .comparison-dashboard .left-panel,
  .comparison-dashboard .right-panel {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
  }

  .comparison-dashboard .center-panel {
    display: flex !important;
    min-height: 0 !important;
    flex-direction: column !important;
  }

  .comparison-dashboard .map-grid {
    height: 460px !important;
    min-height: 460px !important;
  }

  .comparison-dashboard .bottom-analysis-panel {
    height: 260px !important;
    min-height: 260px !important;
  }
}
</style>
