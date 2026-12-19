
<script setup>
import { computed } from 'vue'
import StatCard from './StatCard.vue'

const props = defineProps({
  community: {
    type: Object,
    default: null
  }
})

const emit = defineEmits([
  'close',
  'locate'
])

// 住户数量来源
const householdMethods = {
  reported: '原始属性记录',
  floor_area_estimation: '建筑面积估算',
  population_estimation: '人口反推估算',
  unavailable: '无法估算'
}

// 停车位数量来源
const parkingMethods = {
  reported: '原始停车位记录',
  partial_reported_estimation: '部分记录辅助估算',
  reported_lower_bound: '已有记录下限',
  ratio_estimation: '分年代配比估算',
  unavailable: '无法估算'
}

// 人口数据来源
const populationMethods = {
  polygon_allocation: '匹配用地面分配',
  buffer_allocation: '点位缓冲区分配',
  unallocated: '未分配人口',
  no_geometry: '缺少空间位置'
}

// 数据可信度
const confidenceLabels = {
  high: '较高',
  medium: '中等',
  low: '较低',
  unknown: '未知'
}

// 数值有效性判断
function valid(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
}

// 数值格式化
function formatNumber(value, digits = 0) {
  if (!valid(value)) return '—'

  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  })
}

// 户均停车位
const parkingRatio = computed(() => {
  const c = props.community

  if (!c) return null

  if (
    valid(c.estimated_households) &&
    Number(c.estimated_households) > 0 &&
    valid(c.estimated_parking)
  ) {
    return Number(c.estimated_parking) /
      Number(c.estimated_households)
  }

  return null
})

// 每百户停车位数量
const parkingPer100 = computed(() =>
  parkingRatio.value === null
    ? null
    : parkingRatio.value * 100
)

// 停车配置进度条
const parkingBarWidth = computed(() =>
  parkingPer100.value === null
    ? 0
    : Math.min(100, Math.max(0, parkingPer100.value))
)

// 建成年代
const yearGroup = computed(() => {
  const year = props.community?.built_year

  if (!valid(year)) return '未知'
  if (year < 2000) return '2000年以前'
  if (year < 2010) return '2000—2009年'
  if (year < 2016) return '2010—2015年'

  return '2016年及以后'
})

// 地图定位
function locate() {
  if (props.community) {
    emit('locate', props.community.community_id)
  }
}
</script>

<template>
  <div v-if="community" class="community-detail">

    <!-- 小区名称与关闭按钮 -->
    <div class="detail-header">
      <div class="detail-heading">
        <div class="detail-tag">居民小区详情</div>

        <h2>{{ community.community_name }}</h2>

        <div class="detail-subtitle">
          {{ community.district_name || '未知行政区' }}
          ·
          {{
            valid(community.built_year)
              ? community.built_year + '年建成'
              : '建成年代未知'
          }}
        </div>
      </div>

      <button
        class="close-button"
        aria-label="关闭小区详情"
        @click="emit('close')"
      >
        ×
      </button>
    </div>

    <!-- 模拟数据提示 -->
    <div v-if="community.is_mock" class="mock-note">
      当前为模拟数据，仅用于功能开发测试
    </div>

    <!-- 基础属性 -->
    <section class="detail-section">
      <h3>基础属性</h3>

      <div class="detail-grid">
        <StatCard
          title="估算人口"
          :value="formatNumber(community.estimated_population)"
          unit="人"
        />

        <StatCard
          title="住户数量"
          :value="formatNumber(community.estimated_households)"
          unit="户"
          color="var(--workspace-green)"
        />

        <StatCard
          title="停车位数量"
          :value="formatNumber(community.estimated_parking)"
          unit="个"
          color="var(--workspace-orange)"
        />

        <StatCard
          title="户均停车位"
          :value="formatNumber(parkingRatio, 3)"
          unit="个/户"
        />
      </div>
    </section>

    <!-- 停车资源配置 -->
    <section class="detail-section">
      <h3>停车资源配置</h3>

      <div class="parking-label">
        <span>每百户停车位数量</span>

        <strong>
          {{ formatNumber(parkingPer100, 1) }} 个
        </strong>
      </div>

      <div class="parking-track">
        <div
          class="parking-fill"
          :style="{ width: parkingBarWidth + '%' }"
        ></div>
      </div>

      <div class="parking-scale">
        <span>0</span>
        <span>50</span>
        <span>100个/百户</span>
      </div>

      <div class="detail-note">
        停车位数量反映基础停车资源配置水平，
        不等同于可安装私人充电桩的停车位数量。
      </div>
    </section>

    <!-- 小区其他属性 -->
    <section class="detail-section">
      <h3>其他基础属性</h3>

      <div class="attribute-row">
        <span>小区编号</span>
        <strong>{{ community.community_id }}</strong>
      </div>

      <div class="attribute-row">
        <span>建成年代分组</span>
        <strong>{{ yearGroup }}</strong>
      </div>

      <div class="attribute-row">
        <span>住宅类型</span>
        <strong>
          {{ community.residential_type || '未知' }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>用地面积</span>
        <strong>
          {{ formatNumber(community.land_area_m2) }} m²
        </strong>
      </div>

      <div class="attribute-row">
        <span>容积率</span>
        <strong>
          {{ formatNumber(community.floor_area_ratio, 2) }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>物业费</span>
        <strong>
          {{ formatNumber(community.property_fee, 2) }}
          元/m²/月
        </strong>
      </div>
    </section>

    <!-- 数据来源 -->
    <section class="detail-section">
      <h3>数据来源与质量</h3>

      <div class="attribute-row">
        <span>人口数据来源</span>
        <strong>
          {{
            populationMethods[community.population_method]
            || '未提供'
          }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>住户数量来源</span>
        <strong>
          {{
            householdMethods[community.household_method]
            || '未知'
          }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>停车位来源</span>
        <strong>
          {{
            parkingMethods[community.parking_method]
            || '未知'
          }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>住户数据可信度</span>

        <strong
          class="confidence"
          :class="community.household_confidence"
        >
          {{
            confidenceLabels[community.household_confidence]
            || '未知'
          }}
        </strong>
      </div>

      <div class="attribute-row">
        <span>供需模型计算条件</span>

        <strong
          :class="community.model_eligible
            ? 'eligible' : 'ineligible'"
        >
          {{
            community.model_eligible === true
              ? '具备'
              : community.model_eligible === false
                ? '数据不足'
                : '未知'
          }}
        </strong>
      </div>

      <div
        v-if="community.quality_flags?.length"
        class="quality-warning"
      >
        数据质量标记：
        {{ community.quality_flags.join('、') }}
      </div>
    </section>

    <!-- 地图定位 -->
    <button
      class="locate-button"
      @click="locate"
    >
      地图定位
    </button>

    <div class="detail-footer">
      数据可信度为相对来源等级，
      不代表经过统计验证的置信水平。
    </div>

  </div>
</template>

<style scoped>
.community-detail {
  width: 100%;
  height: 100%;
  padding: 18px;
  background: var(--workspace-surface);
  border-radius: 8px;
  overflow-y: auto;
  color: var(--workspace-text);
}

.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}

.detail-heading {
  flex: 1;
  min-width: 0;
}

.detail-tag {
  font-size: 11px;
  color: var(--workspace-accent);
  margin-bottom: 7px;
}

.detail-heading h2 {
  font-size: 18px;
  line-height: 1.5;
  margin: 0 0 8px;
  color: var(--workspace-text);
  overflow-wrap: anywhere;
}

.detail-subtitle {
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.close-button {
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  padding: 0;
  background: var(--workspace-surface-soft);
  border: none;
  border-radius: 4px;
  color: var(--workspace-text-soft);
  font-size: 21px;
  cursor: pointer;
}

.close-button:hover {
  background: var(--workspace-surface-soft);
}

.mock-note {
  margin-top: 15px;
  padding: 9px;
  background: var(--community-warning-bg);
  color: var(--workspace-orange);
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.6;
}

.detail-section {
  margin-top: 20px;
  padding-top: 15px;
  border-top: 1px solid var(--workspace-line);
}

.detail-section h3 {
  font-size: 14px;
  color: var(--workspace-text);
  margin: 0 0 14px;
  padding-left: 8px;
  border-left: 3px solid var(--workspace-accent);
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}

.parking-label {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 10px;
}

.parking-label strong {
  color: var(--workspace-accent);
  font-size: 16px;
}

.parking-track {
  height: 12px;
  background: var(--workspace-surface-soft);
  border-radius: 3px;
  overflow: hidden;
}

.parking-fill {
  height: 100%;
  background: var(--workspace-accent);
  border-radius: 3px;
  transition: width .3s ease;
}

.parking-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 7px;
  font-size: 10px;
  color: var(--workspace-text-soft);
}

.attribute-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid #f0f3f6;
  font-size: 12px;
}

.attribute-row span {
  color: var(--workspace-text-soft);
  flex-shrink: 0;
}

.attribute-row strong {
  text-align: right;
  font-weight: 500;
  color: var(--workspace-text);
  overflow-wrap: anywhere;
}

.confidence {
  padding: 3px 8px;
  border-radius: 3px;
}

.confidence.high {
  background: var(--community-success-bg);
  color: var(--workspace-green);
}

.confidence.medium {
  background: var(--workspace-accent-soft);
  color: var(--workspace-accent);
}

.confidence.low {
  background: var(--community-warning-bg);
  color: var(--workspace-orange);
}

.confidence.unknown {
  background: var(--workspace-surface-soft);
  color: var(--workspace-text-soft);
}

.attribute-row .eligible {
  color: var(--workspace-green);
}

.attribute-row .ineligible {
  color: var(--workspace-red);
}

.detail-note,
.detail-footer {
  font-size: 11px;
  color: var(--workspace-text-soft);
  line-height: 1.8;
  margin-top: 12px;
}

.quality-warning {
  padding: 10px;
  margin-top: 12px;
  background: var(--community-warning-bg);
  color: var(--workspace-orange);
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.8;
}

.locate-button {
  width: 100%;
  margin-top: 20px;
  padding: 11px;
  background: var(--community-primary);
  color: #ffffff;
  border: none;
  border-radius: 5px;
  font-size: 13px;
  cursor: pointer;
}

.locate-button:hover {
  background: var(--community-primary);
}
</style>
