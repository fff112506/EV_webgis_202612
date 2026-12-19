
<script setup>
// ========================================
// 小区充电供需筛选面板
// ========================================

const props = defineProps({

  districts: {
    type: Array,
    default: () => []
  },

  filters: {
    type: Object,
    required: true
  },

  activeLayer: {
    type: String,
    default: 'home_satisfaction'
  },

  totalCount: {
    type: Number,
    default: 0
  },

  filteredCount: {
    type: Number,
    default: 0
  }
})

const emit = defineEmits([
  'update:filters',
  'update:activeLayer',
  'reset'
])

// ========================================
// 1. 供需状态筛选选项
// ========================================

const statusOptions = [
  { value: 'all', label: '全部供需状态' },
  { value: 'sufficient', label: '供给充足' },
  { value: 'moderate', label: '基本满足' },
  { value: 'insufficient', label: '供给不足' },
  { value: 'severe', label: '严重不足' },
  { value: 'no_demand', label: '无内部充电需求' },
  { value: 'unavailable', label: '数据不可用' }
]

// 内部需求满足率筛选
const satisfactionOptions = [
  { value: 'all', label: '全部满足率区间' },
  { value: 'below20', label: '低于20%' },
  { value: '20_40', label: '20% — 低于40%' },
  { value: '40_60', label: '40% — 低于60%' },
  { value: '60_80', label: '60% — 低于80%' },
  { value: 'above80', label: '80%及以上' },
  { value: 'unknown', label: '无有效满足率' }
]

// 内部充电缺口筛选
const gapOptions = [
  { value: 'all', label: '全部缺口规模' },
  { value: 'below100', label: '低于100 kWh/日' },
  { value: '100_200', label: '100 — 低于200 kWh/日' },
  { value: '200_400', label: '200 — 低于400 kWh/日' },
  { value: '400_600', label: '400 — 低于600 kWh/日' },
  { value: 'above600', label: '600 kWh/日及以上' },
  { value: 'unknown', label: '数据缺失' }
]

// ========================================
// 2. 供需专题图层
// ========================================

const layerOptions = [
  {
    value: 'nev',
    label: '新能源汽车保有量',
    color: '#367EAE'
  },
  {
    value: 'private_chargers',
    label: '私人充电桩数量',
    color: '#3B9274'
  },
  {
    value: 'total_demand',
    label: '日均充电总需求',
    color: '#795AA8'
  },
  {
    value: 'home_supply',
    label: '内部有效充电供给',
    color: '#39856A'
  },
  {
    value: 'home_satisfaction',
    label: '内部需求满足率',
    color: '#E68A65'
  },
  {
    value: 'home_gap',
    label: '内部充电缺口',
    color: '#CD5548'
  },
  {
    value: 'external_demand',
    label: '外部充电需求',
    color: '#CC7C29'
  }
]

// ========================================
// 3. 筛选及图层交互
// ========================================

function updateFilter(key, value) {
  emit('update:filters', {
    ...props.filters,
    [key]: value
  })
}

function changeLayer(value) {
  emit('update:activeLayer', value)
}

function resetFilters() {
  emit('reset')
}
</script>

<template>
  <aside class="balance-filter">

    <!-- 面板标题 -->
    <div class="panel-header">
      <h3>供需筛选与图层控制</h3>

      <button
        class="reset-button"
        @click="resetFilters"
      >
        重置
      </button>
    </div>

    <!-- 小区属性筛选 -->
    <section class="filter-section">

      <h4 class="section-title">
        小区供需筛选
      </h4>

      <!-- 小区名称 -->
      <div class="filter-item">

        <label for="balance-keyword">
          小区名称
        </label>

        <input
          id="balance-keyword"
          type="text"
          placeholder="输入小区名称"
          :value="filters.keyword"
          @input="
            updateFilter(
              'keyword',
              $event.target.value
            )
          "
        />

      </div>

      <!-- 行政区 -->
      <div class="filter-item">

        <label for="balance-district">
          行政区划
        </label>

        <select
          id="balance-district"
          :value="filters.district"
          @change="
            updateFilter(
              'district',
              $event.target.value
            )
          "
        >
          <option value="all">
            全部行政区
          </option>

          <option
            v-for="district in districts"
            :key="district.id"
            :value="String(district.id)"
          >
            {{ district.name }}
          </option>
        </select>

      </div>

      <!-- 供需状态 -->
      <div class="filter-item">

        <label for="balance-status">
          供需平衡状态
        </label>

        <select
          id="balance-status"
          :value="filters.status"
          @change="
            updateFilter(
              'status',
              $event.target.value
            )
          "
        >
          <option
            v-for="item in statusOptions"
            :key="item.value"
            :value="item.value"
          >
            {{ item.label }}
          </option>
        </select>

      </div>

      <!-- 内部需求满足率 -->
      <div class="filter-item">

        <label for="balance-satisfaction">
          内部需求满足率
        </label>

        <select
          id="balance-satisfaction"
          :value="filters.satisfaction"
          @change="
            updateFilter(
              'satisfaction',
              $event.target.value
            )
          "
        >
          <option
            v-for="item in satisfactionOptions"
            :key="item.value"
            :value="item.value"
          >
            {{ item.label }}
          </option>
        </select>

      </div>

      <!-- 内部充电缺口 -->
      <div class="filter-item">

        <label for="balance-gap">
          内部充电缺口
        </label>

        <select
          id="balance-gap"
          :value="filters.gap"
          @change="
            updateFilter(
              'gap',
              $event.target.value
            )
          "
        >
          <option
            v-for="item in gapOptions"
            :key="item.value"
            :value="item.value"
          >
            {{ item.label }}
          </option>
        </select>

      </div>

      <!-- 筛选结果统计 -->
      <div class="filter-result">

        <div class="result-label">
          当前筛选结果
        </div>

        <div class="result-value">

          <strong>{{ filteredCount }}</strong>

          <span>
            / {{ totalCount }} 个小区
          </span>

        </div>

      </div>

    </section>

    <!-- 专题图层控制 -->
    <section class="layer-section">

      <h4 class="section-title">
        供需专题图层
      </h4>

      <label
        v-for="layer in layerOptions"
        :key="layer.value"
        class="layer-option"
        :class="{
          active: activeLayer === layer.value
        }"
      >

        <input
          type="radio"
          name="balance-thematic-layer"
          :value="layer.value"
          :checked="activeLayer === layer.value"
          @change="changeLayer(layer.value)"
        />

        <span
          class="layer-symbol"
          :style="{
            backgroundColor: layer.color
          }"
        ></span>

        <span class="layer-name">
          {{ layer.label }}
        </span>

      </label>

    </section>

    <!-- 数据说明 -->
    <div class="panel-note">

      供需指标均为模型估算结果，
      不代表实际充电设施调查数据。

      内部有效供给已考虑私人充电桩
      的服务对象及容量约束。

    </div>

  </aside>
</template>

<style scoped>
.balance-filter {
  width: 245px;
  height: 100%;
  flex-shrink: 0;
  min-height: 0;
  overflow-y: auto;
  padding: 18px;
  background: var(--workspace-surface);
  border-radius: 8px;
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
  font-size: 15px;
  color: var(--workspace-text);
}

.reset-button {
  flex-shrink: 0;
  padding: 6px 10px;
  border: none;
  border-radius: 4px;
  background: var(--workspace-surface-soft);
  color: var(--workspace-accent);
  font-size: 12px;
}

.reset-button:hover {
  background: var(--workspace-accent-soft);
}

/* 筛选区域 */
.filter-section {
  padding-bottom: 20px;
  border-bottom: 1px solid var(--workspace-line);
}

.section-title {
  margin: 0 0 16px;
  padding-left: 8px;
  border-left: 3px solid var(--workspace-accent);
  font-size: 14px;
  color: var(--workspace-text);
}

.filter-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 15px;
}

.filter-item label {
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.filter-item input,
.filter-item select {
  width: 100%;
  min-width: 0;
  height: 36px;
  padding: 0 10px;
  border: 1px solid var(--workspace-line);
  border-radius: 5px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text);
  font-size: 12px;
  outline: none;
}

.filter-item input:focus,
.filter-item select:focus {
  border-color: var(--workspace-line-strong);
  background: var(--workspace-surface);
}

/* 筛选结果 */
.filter-result {
  margin-top: 18px;
  padding: 13px;
  border-radius: 5px;
  background: var(--workspace-surface-soft);
}

.result-label {
  margin-bottom: 5px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.result-value {
  display: flex;
  align-items: baseline;
  gap: 5px;
}

.result-value strong {
  font-size: 26px;
  color: var(--workspace-accent);
}

.result-value span {
  font-size: 11px;
  color: var(--workspace-text-soft);
}

/* 专题图层 */
.layer-section {
  padding-top: 20px;
}

.layer-option {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 37px;
  margin-bottom: 5px;
  padding: 8px;
  border: 1px solid transparent;
  border-radius: 5px;
  cursor: pointer;
}

.layer-option:hover {
  background: var(--workspace-surface-soft);
}

.layer-option.active {
  background: var(--workspace-surface-soft);
  border-color: var(--workspace-line-strong);
}

.layer-option input {
  margin: 0;
  accent-color: var(--workspace-accent);
}

.layer-symbol {
  width: 10px;
  height: 10px;
  flex-shrink: 0;
  border-radius: 50%;
}

.layer-name {
  font-size: 12px;
  color: var(--workspace-text);
}

/* 数据说明 */
.panel-note {
  margin-top: 18px;
  padding: 12px;
  border-radius: 5px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text-soft);
  font-size: 11px;
  line-height: 1.9;
}
</style>
