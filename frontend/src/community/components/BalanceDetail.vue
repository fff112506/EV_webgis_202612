<script setup>
import { computed } from 'vue'

// ========================================
// 1. 组件属性及事件
// ========================================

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

const data = computed(() => props.community ?? {})

// ========================================
// 2. 数值格式化
// ========================================

function isValid(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
}

function formatNumber(value, digits = 0) {
  if (!isValid(value)) return '—'

  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  })
}

function formatPercent(value) {
  if (!isValid(value)) return '—'

  return `${(Number(value) * 100).toFixed(2)}%`
}

function barWidth(value, total) {
  if (
    !isValid(value) ||
    !isValid(total) ||
    Number(total) <= 0
  ) {
    return '0%'
  }

  return `${Math.max(
    0,
    Math.min(100, Number(value) / Number(total) * 100)
  )}%`
}

// ========================================
// 3. 供需状态配置
// ========================================

const statusConfigs = {
  sufficient: {
    label: '供给充足',
    color: 'var(--workspace-green)',
    background: 'var(--community-success-bg)'
  },
  moderate: {
    label: '基本满足',
    color: '#72bdaa',
    background: 'var(--community-success-bg)'
  },
  insufficient: {
    label: '供给不足',
    color: 'var(--workspace-orange)',
    background: 'var(--community-warning-bg)'
  },
  severe: {
    label: '严重不足',
    color: 'var(--workspace-red)',
    background: 'var(--community-danger-bg)'
  },
  no_demand: {
    label: '无内部需求',
    color: 'var(--workspace-text-soft)',
    background: 'var(--workspace-surface-soft)'
  },
  unavailable: {
    label: '数据不可用',
    color: 'var(--workspace-text-soft)',
    background: 'var(--workspace-surface-soft)'
  }
}

const status = computed(() =>
  statusConfigs[data.value.balance_status]
  ?? statusConfigs.unavailable
)

// ========================================
// 4. 小区基础规模
// ========================================

const basicCards = computed(() => [
  {
    name: '估算住户',
    value: data.value.estimated_households,
    unit: '户',
    digits: 0
  },
  {
    name: '停车位',
    value: data.value.estimated_parking,
    unit: '个',
    digits: 0
  },
  {
    name: '新能源汽车',
    value: data.value.estimated_nev,
    unit: '辆',
    digits: 1
  },
  {
    name: '私人充电桩',
    value: data.value.private_chargers,
    unit: '个',
    digits: 1
  }
])

// ========================================
// 5. 新能源汽车构成
// ========================================

const vehicleItems = computed(() => [
  {
    name: '纯电动汽车（BEV）',
    value: data.value.estimated_bev,
    color: 'var(--workspace-accent)'
  },
  {
    name: '插电式混合动力汽车（PHEV）',
    value: data.value.estimated_phev,
    color: '#75b99b'
  }
])

// ========================================
// 6. 私人充电桩测算过程
// ========================================

const parkingItems = computed(() => [
  {
    name: '小区停车位',
    value: data.value.estimated_parking,
    color: '#a8cde3'
  },
  {
    name: '固定停车位',
    value: data.value.fixed_parking,
    color: '#6ca6ce'
  },
  {
    name: '具备安装条件的停车位',
    value: data.value.installable_parking,
    color: 'var(--workspace-accent)'
  },
  {
    name: '潜在车桩配对数量',
    value: data.value.potential_chargers,
    color: 'var(--workspace-accent)'
  },
  {
    name: '估算私人充电桩',
    value: data.value.private_chargers,
    color: 'var(--workspace-green)'
  }
])

// ========================================
// 7. 内部供需满足率环形图
// ========================================

const satisfactionBackground = computed(() => {
  const value = data.value.home_satisfaction

  if (!isValid(value)) {
    return 'var(--workspace-surface-soft)'
  }

  const percent = Math.max(
    0,
    Math.min(100, Number(value) * 100)
  )

  return `conic-gradient(
    ${status.value.color} 0% ${percent}%,
    var(--workspace-surface-soft) ${percent}% 100%
  )`
})

// ========================================
// 8. 充电需求及供给指标
// ========================================

const energyItems = computed(() => [
  {
    name: '日均充电总需求',
    value: data.value.total_demand,
    color: '#b4a0eb'
  },
  {
    name: '内部充电需求',
    value: data.value.home_demand,
    color: '#75b8e2'
  },
  {
    name: '内部已满足需求',
    value: data.value.home_supply,
    color: 'var(--workspace-green)'
  },
  {
    name: '内部充电缺口',
    value: data.value.home_gap,
    color: 'var(--workspace-red)'
  }
])

// ========================================
// 9. 外部充电需求构成
// ========================================

const externalItems = computed(() => [
  {
    name: '主动外部需求',
    value: data.value.voluntary_external_demand,
    color: '#75b8e2'
  },
  {
    name: '被动外溢需求',
    value: data.value.forced_external_demand,
    color: 'var(--workspace-red)'
  }
])

// ========================================
// 10. 标准化供需指标
// ========================================

const normalizedItems = computed(() => [
  {
    name: '户均停车位',
    value: formatNumber(
      data.value.parking_per_household, 2
    ),
    unit: '个/户'
  },
  {
    name: '每百户新能源汽车',
    value: formatNumber(
      data.value.nev_per_100_households, 2
    ),
    unit: '辆'
  },
  {
    name: '每百户私人充电桩',
    value: formatNumber(
      data.value.chargers_per_100_households, 2
    ),
    unit: '个'
  },
  {
    name: '每百户内部充电缺口',
    value: formatNumber(
      data.value.gap_per_100_households, 2
    ),
    unit: 'kWh/日'
  },
  {
    name: '私人充电桩覆盖率',
    value: formatPercent(
      data.value.charger_coverage
    ),
    unit: ''
  },
  {
    name: '外部充电依赖率',
    value: formatPercent(
      data.value.external_dependency
    ),
    unit: ''
  }
])

// ========================================
// 11. 模型约束诊断
// ========================================

const diagnosis = computed(() => {
  const item = data.value

  if (item.balance_available !== true) {
    return '基础属性缺失或不满足建模条件，暂时无法进行供需诊断。'
  }

  if (!isValid(item.home_demand) ||
      item.home_demand <= 0) {
    return '当前模型未产生有效内部充电需求，不进行供需失衡判断。'
  }

  const messages = []

  // 判断停车位安装条件是否构成约束
  if (
    isValid(item.installable_parking) &&
    isValid(item.estimated_nev) &&
    item.installable_parking < item.estimated_nev
  ) {
    messages.push(
      '模型估算的可安装停车位数量低于新能源汽车数量，停车位安装条件构成供给约束。'
    )
  }

  // 判断私人充电桩覆盖是否构成约束
  if (
    isValid(item.charger_coverage) &&
    item.charger_coverage < 1
  ) {
    messages.push(
      `私人充电桩车辆覆盖率为${formatPercent(
        item.charger_coverage
      )}，部分车辆无法通过对应私人充电桩满足内部需求。`
    )
  }

  // 判断充电容量是否构成约束
  if (
    isValid(item.effective_capacity) &&
    isValid(item.accessible_home_demand) &&
    item.effective_capacity + 0.000001 <
    item.accessible_home_demand
  ) {
    messages.push(
      '充电桩有效容量低于其服务对象的内部充电需求，存在容量约束。'
    )
  }

  // 判断内部缺口是否产生外溢需求
  if (
    isValid(item.home_gap) &&
    item.home_gap > 0.000001
  ) {
    messages.push(
      `预计每日产生${formatNumber(
        item.home_gap, 2
      )} kWh的被动外溢充电需求。`
    )
  }

  if (messages.length === 0) {
    messages.push(
      '当前模型参数下未发现明显的内部充电供给约束。'
    )
  }

  return messages.join('')
})

// ========================================
// 12. 地图定位
// ========================================

function locateCommunity() {
  if (props.community) {
    emit('locate', props.community.community_id)
  }
}
</script>

<template>
  <aside
    v-if="community"
    class="balance-detail"
  >

    <!-- 面板标题 -->
    <div class="panel-header">

      <h3>小区充电供需详情</h3>

      <button
        class="close-button"
        aria-label="关闭详情"
        @click="emit('close')"
      >
        ×
      </button>

    </div>

    <!-- 小区信息 -->
    <div class="community-header">

      <h2>
        {{ data.community_name || '未命名小区' }}
      </h2>

      <div class="community-meta">

        <span>
          {{ data.district_name || '未知行政区' }}
          ·
          {{
            data.built_year
              ? `${data.built_year}年建成`
              : '建成年份未知'
          }}
        </span>

        <span
          class="status-tag"
          :style="{
            color: status.color,
            backgroundColor: status.background
          }"
        >
          {{ status.label }}
        </span>

      </div>

      <button
        class="locate-button"
        @click="locateCommunity"
      >
        ◎ 定位当前小区
      </button>

    </div>

    <!-- 基础规模统计 -->
    <div class="basic-grid">

      <div
        v-for="item in basicCards"
        :key="item.name"
        class="basic-card"
      >

        <div class="card-label">
          {{ item.name }}
        </div>

        <div class="card-value">
          {{ formatNumber(item.value, item.digits) }}
        </div>

        <div class="card-unit">
          {{ item.unit }}
        </div>

      </div>

    </div>

    <!-- 数据不可用 -->
    <div
      v-if="data.balance_available !== true"
      class="empty-state"
    >
      当前小区缺少必要的模型输入，
      暂时无法进行充电供需测算。
    </div>

    <template v-else>

      <!-- 内部充电供需平衡 -->
      <section class="detail-section">

        <h4>内部充电供需平衡</h4>

        <div class="satisfaction-chart">

          <div
            class="satisfaction-ring"
            :style="{
              background: satisfactionBackground
            }"
          >

            <div class="ring-center">

              <strong :style="{ color: status.color }">
                {{ formatPercent(data.home_satisfaction) }}
              </strong>

              <span>内部满足率</span>

            </div>

          </div>

          <div class="satisfaction-values">

            <div>
              <span>内部充电需求</span>
              <strong>
                {{ formatNumber(data.home_demand, 2) }}
              </strong>
            </div>

            <div>
              <span>内部已满足需求</span>
              <strong style="color: #39856a">
                {{ formatNumber(data.home_supply, 2) }}
              </strong>
            </div>

            <div>
              <span>内部充电缺口</span>
              <strong style="color: #b84242">
                {{ formatNumber(data.home_gap, 2) }}
              </strong>
            </div>

          </div>

        </div>

        <div class="chart-unit">
          单位：kWh/日
        </div>

      </section>

      <!-- 新能源汽车构成 -->
      <section class="detail-section">

        <h4>新能源汽车构成</h4>

        <div
          v-for="item in vehicleItems"
          :key="item.name"
          class="bar-item"
        >

          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong>
              {{ formatNumber(item.value, 1) }} 辆
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.value,
                  data.estimated_nev
                ),
                backgroundColor: item.color
              }"
            ></div>

          </div>

        </div>

      </section>

      <!-- 私人充电桩测算 -->
      <section class="detail-section">

        <h4>私人充电桩测算过程</h4>

        <div
          v-for="item in parkingItems"
          :key="item.name"
          class="bar-item"
        >

          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong>
              {{ formatNumber(item.value, 1) }} 个
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.value,
                  data.estimated_parking
                ),
                backgroundColor: item.color
              }"
            ></div>

          </div>

        </div>

        <div class="coverage-note">

          <span>私人充电桩车辆覆盖率</span>

          <strong>
            {{ formatPercent(data.charger_coverage) }}
          </strong>

        </div>

      </section>

      <!-- 充电需求与供给 -->
      <section class="detail-section">

        <h4>充电需求与供给对比</h4>

        <div
          v-for="item in energyItems"
          :key="item.name"
          class="bar-item"
        >

          <div class="bar-header">

            <span>{{ item.name }}</span>

            <strong>
              {{ formatNumber(item.value, 2) }}
            </strong>

          </div>

          <div class="bar-track">

            <div
              class="bar-fill"
              :style="{
                width: barWidth(
                  item.value,
                  data.total_demand
                ),
                backgroundColor: item.color
              }"
            ></div>

          </div>

        </div>

        <div class="chart-unit">
          单位：kWh/日
        </div>

        <div class="capacity-note">

          <div class="attribute-row">

            <span>理论充电容量</span>

            <strong>
              {{ formatNumber(data.theoretical_supply, 2) }}
            </strong>

          </div>

          <div class="attribute-row">

            <span>有效充电容量</span>

            <strong>
              {{ formatNumber(data.effective_capacity, 2) }}
            </strong>

          </div>

          <div class="attribute-row">

            <span>可服务对象内部需求</span>

            <strong>
              {{ formatNumber(data.accessible_home_demand, 2) }}
            </strong>

          </div>

          <p>
            单位：kWh/日。
            有效充电容量不等于实际可满足需求，
            还需要考虑私人充电桩的服务对象限制。
          </p>

        </div>

      </section>

      <!-- 外部充电需求 -->
      <section class="detail-section">

        <h4>外部充电需求</h4>

        <div class="external-total">

          <strong>
            {{ formatNumber(data.external_demand, 2) }}
          </strong>

          <span>kWh/日</span>

        </div>

        <div class="stacked-bar">

          <div
            v-for="item in externalItems"
            :key="item.name"
            :style="{
              width: barWidth(
                item.value,
                data.external_demand
              ),
              backgroundColor: item.color
            }"
          ></div>

        </div>

        <div
          v-for="item in externalItems"
          :key="item.name"
          class="external-legend"
        >

          <span
            class="legend-dot"
            :style="{
              backgroundColor: item.color
            }"
          ></span>

          <span>{{ item.name }}</span>

          <strong>
            {{ formatNumber(item.value, 2) }}
          </strong>

        </div>

        <div class="coverage-note">

          <span>外部充电依赖率</span>

          <strong style="color: #cc7c29">
            {{ formatPercent(data.external_dependency) }}
          </strong>

        </div>

      </section>

      <!-- 标准化指标 -->
      <section class="detail-section">

        <h4>标准化供需指标</h4>

        <div
          v-for="item in normalizedItems"
          :key="item.name"
          class="attribute-row"
        >

          <span>{{ item.name }}</span>

          <strong>
            {{ item.value }} {{ item.unit }}
          </strong>

        </div>

      </section>

      <!-- 供需诊断 -->
      <section class="detail-section">

        <h4>小区内部供需诊断</h4>

        <div class="diagnosis-box">
          {{ diagnosis }}
        </div>

      </section>

    </template>

    <!-- 模型信息 -->
    <div class="panel-note">

      <div>
        模型版本：
        {{ data.model_version || '—' }}
      </div>

      <div>
        数据模式：
        {{
          data.is_mock || data.parameter_mode === 'mock'
            ? '模拟数据与测试参数'
            : '数据库模型估算'
        }}
      </div>

      <p>
        基于小区基础数据库、车辆保有量统计及充电行为参数，
        开展居民充电供需测算。
        车辆、停车位及充电设施的推算数量保留小数作为统计期望值。
        供需诊断结果反映当前模型及参数下的供需约束，
        不代表实地调查结论。
      </p>

    </div>

  </aside>
</template>

<style scoped>
.balance-detail {
  width: 100%;
  height: 100%;
  min-height: 0;
  overflow-y: auto;
  box-sizing: border-box;
  padding: 18px;
  border-radius: 8px;
  background: var(--workspace-surface);
  color: var(--workspace-text);
}

/* 面板标题 */
.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 20px;
}

.panel-header h3 {
  margin: 0;
  font-size: 16px;
  color: var(--workspace-text);
}

.close-button {
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  border-radius: 4px;
  background: var(--workspace-surface-soft);
  color: var(--workspace-text-soft);
  font-size: 22px;
  cursor: pointer;
}

.close-button:hover {
  background: var(--workspace-surface-soft);
}

/* 小区信息 */
.community-header h2 {
  margin: 0 0 10px;
  font-size: 19px;
  color: var(--workspace-text);
  overflow-wrap: anywhere;
}

.community-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

.status-tag {
  padding: 5px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
}

.locate-button {
  width: 100%;
  margin: 15px 0;
  padding: 10px;
  border: 1px solid var(--workspace-line);
  border-radius: 5px;
  background: var(--workspace-surface-soft);
  color: var(--workspace-accent);
  font-size: 12px;
  cursor: pointer;
}

.locate-button:hover {
  background: var(--workspace-accent-soft);
}

/* 基础统计卡片 */
.basic-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}

.basic-card {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  background: var(--workspace-surface-soft);
}

.card-label {
  margin-bottom: 9px;
  color: var(--workspace-text-soft);
  font-size: 12px;
}

.card-value {
  font-size: 22px;
  font-weight: 700;
  color: var(--workspace-accent);
  font-variant-numeric: tabular-nums;
}

.card-unit {
  margin-top: 5px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

/* 详情分区 */
.detail-section {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--workspace-line);
}

.detail-section h4 {
  margin: 0 0 17px;
  padding-left: 8px;
  border-left: 3px solid var(--workspace-accent);
  font-size: 14px;
  color: var(--workspace-text);
}

/* 满足率环形图 */
.satisfaction-chart {
  display: flex;
  align-items: center;
  gap: 14px;
}

.satisfaction-ring {
  position: relative;
  width: 112px;
  height: 112px;
  flex-shrink: 0;
  border-radius: 50%;
}

.ring-center {
  position: absolute;
  inset: 11px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--workspace-surface);
}

.ring-center strong {
  font-size: 20px;
}

.ring-center span {
  margin-top: 5px;
  font-size: 10px;
  color: var(--workspace-text-soft);
}

.satisfaction-values {
  flex: 1;
  min-width: 0;
}

.satisfaction-values > div {
  margin-bottom: 10px;
}

.satisfaction-values > div:last-child {
  margin-bottom: 0;
}

.satisfaction-values span {
  display: block;
  margin-bottom: 3px;
  font-size: 11px;
  color: var(--workspace-text-soft);
}

.satisfaction-values strong {
  font-size: 15px;
  font-weight: 700;
  color: var(--workspace-text);
  font-variant-numeric: tabular-nums;
}

.chart-unit {
  margin-top: 10px;
  font-size: 11px;
  color: var(--workspace-text-soft);
  text-align: right;
}

/* 数据不可用提示 */
.empty-state {
  margin-top: 18px;
  padding: 16px 14px;
  border: 1px dashed var(--workspace-line);
  border-radius: 6px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text-soft);
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}

/* 横向条形图 */
.bar-item {
  margin-bottom: 12px;
}

.bar-item:last-of-type {
  margin-bottom: 0;
}

.bar-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.bar-header strong {
  color: var(--workspace-text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.bar-track {
  width: 100%;
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--workspace-surface-soft);
}

.bar-fill {
  height: 100%;
  border-radius: 999px;
  transition: width 0.25s ease;
}

/* 覆盖率与依赖率汇总行 */
.coverage-note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 14px;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--workspace-surface-raised);
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.coverage-note strong {
  font-size: 14px;
  color: var(--workspace-accent);
  font-variant-numeric: tabular-nums;
}

/* 容量说明与属性行 */
.capacity-note {
  margin-top: 14px;
  padding: 12px;
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  background: var(--workspace-surface-raised);
}

.capacity-note p {
  margin: 10px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: var(--workspace-text-soft);
}

.attribute-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px solid #eef3f6;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.attribute-row:last-of-type {
  border-bottom: none;
  padding-bottom: 0;
}

.attribute-row strong {
  color: var(--workspace-text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

/* 外部充电需求 */
.external-total {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 12px;
}

.external-total strong {
  font-size: 24px;
  font-weight: 700;
  color: var(--workspace-orange);
  font-variant-numeric: tabular-nums;
}

.external-total span {
  font-size: 12px;
  font-weight: 600;
  color: var(--workspace-orange);
}

.stacked-bar {
  display: flex;
  width: 100%;
  height: 12px;
  margin-bottom: 12px;
  overflow: hidden;
  border-radius: 6px;
  background: var(--workspace-surface-soft);
}

.stacked-bar > div {
  height: 100%;
  transition: width 0.25s ease;
}

.external-legend {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.external-legend strong {
  margin-left: auto;
  color: var(--workspace-text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.legend-dot {
  width: 8px;
  height: 8px;
  flex-shrink: 0;
  border-radius: 50%;
}

/* 供需诊断 */
.diagnosis-box {
  padding: 12px;
  border-radius: 6px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text);
  font-size: 12px;
  line-height: 1.7;
}

/* 底部模型说明 */
.panel-note {
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px solid var(--workspace-line);
  font-size: 11px;
  line-height: 1.6;
  color: var(--workspace-text-soft);
}

.panel-note p {
  margin: 8px 0 0;
}
</style>