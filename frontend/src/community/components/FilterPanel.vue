
<script setup>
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
    default: 'distribution'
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

const yearOptions = [
  { value: 'all', label: '全部年代' },
  { value: 'before2000', label: '2000年以前' },
  { value: '2000_2009', label: '2000—2009年' },
  { value: '2010_2015', label: '2010—2015年' },
  { value: 'after2016', label: '2016年及以后' },
  { value: 'unknown', label: '未知' }
]

const sizeOptions = [
  { value: 'all', label: '全部规模' },
  { value: 'small', label: '200户以下' },
  { value: 'medium', label: '200—499户' },
  { value: 'large', label: '500—999户' },
  { value: 'extra_large', label: '1000户及以上' },
  { value: 'unknown', label: '数据缺失' }
]

const methodOptions = [
  { value: 'all', label: '全部数据来源' },
  { value: 'reported', label: '原始属性记录' },
  { value: 'floor_area_estimation', label: '建筑面积估算' },
  { value: 'population_estimation', label: '人口反推估算' },
  { value: 'unavailable', label: '无法估算' }
]

const layers = [
  {
    value: 'distribution',
    label: '小区空间分布',
    color: '#367EA7'
  },
  {
    value: 'population',
    label: '人口规模分布',
    color: '#174A76'
  },
  {
    value: 'households',
    label: '住户规模分布',
    color: '#39856A'
  },
  {
    value: 'parking',
    label: '停车资源分布',
    color: '#CC7C29'
  },
  {
    value: 'parking_ratio',
    label: '户均停车位分布',
    color: '#B84242'
  }
]

// 更新单个筛选条件
function updateFilter(key, value) {
  emit('update:filters', {
    ...props.filters,
    [key]: value
  })
}
</script>

<template>
  <aside class="filter-panel">

    <div class="panel-header">
      <h2>筛选与图层控制</h2>
      <button
        class="reset-button"
        @click="emit('reset')"
      >
        重置
      </button>
    </div>

    <div class="section-title">小区属性筛选</div>

    <div class="filter-group">
      <label for="community-search">小区名称</label>
      <input
        id="community-search"
        type="search"
        placeholder="输入小区名称"
        :value="filters.keyword"
        @input="updateFilter('keyword', $event.target.value)"
      />
    </div>

    <div class="filter-group">
      <label for="district-filter">行政区划</label>
      <select
        id="district-filter"
        :value="filters.district"
        @change="updateFilter('district', $event.target.value)"
      >
        <option value="all">全部行政区</option>
        <option
          v-for="district in districts"
          :key="district.id"
          :value="String(district.id)"
        >
          {{ district.name }}
        </option>
      </select>
    </div>

    <div class="filter-group">
      <label for="year-filter">建成年代</label>
      <select
        id="year-filter"
        :value="filters.year"
        @change="updateFilter('year', $event.target.value)"
      >
        <option
          v-for="item in yearOptions"
          :key="item.value"
          :value="item.value"
        >
          {{ item.label }}
        </option>
      </select>
    </div>

    <div class="filter-group">
      <label for="size-filter">住户规模</label>
      <select
        id="size-filter"
        :value="filters.size"
        @change="updateFilter('size', $event.target.value)"
      >
        <option
          v-for="item in sizeOptions"
          :key="item.value"
          :value="item.value"
        >
          {{ item.label }}
        </option>
      </select>
    </div>

    <div class="filter-group">
      <label for="method-filter">住户数据来源</label>
      <select
        id="method-filter"
        :value="filters.method"
        @change="updateFilter('method', $event.target.value)"
      >
        <option
          v-for="item in methodOptions"
          :key="item.value"
          :value="item.value"
        >
          {{ item.label }}
        </option>
      </select>
    </div>

    <div class="filter-result">
      <span>当前筛选结果</span>
      <div>
        <strong>{{ filteredCount }}</strong>
        <span> / {{ totalCount }} 个小区</span>
      </div>
    </div>

    <div class="section-divider"></div>

    <div class="section-title">专题图层</div>

    <label
      v-for="layer in layers"
      :key="layer.value"
      class="layer-option"
      :class="{ active: activeLayer === layer.value }"
    >
      <input
        type="radio"
        name="community-layer"
        :value="layer.value"
        :checked="activeLayer === layer.value"
        @change="emit('update:activeLayer', layer.value)"
      />

      <span
        class="layer-symbol"
        :style="{ backgroundColor: layer.color }"
      ></span>

      <span>{{ layer.label }}</span>
    </label>

    <div class="panel-note">
      切换专题图层可查看不同基础特征的空间分布。
      估算结果不等同于实际调查数据。
    </div>

  </aside>
</template>

<style scoped>
.filter-panel {
  width: 245px;
  flex-shrink: 0;
  height: 100%;
  padding: 18px;
  background: var(--workspace-surface);
  border-radius: 8px;
  overflow-y: auto;
  color: var(--workspace-text);
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 22px;
}

.panel-header h2 {
  margin: 0;
  font-size: 16px;
  color: var(--workspace-text);
}

.reset-button {
  width: auto;
  padding: 5px 10px;
  background: var(--workspace-surface-soft);
  color: var(--workspace-accent);
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
}

.reset-button:hover {
  background: var(--workspace-accent-soft);
}

.section-title {
  margin-bottom: 14px;
  font-size: 14px;
  font-weight: 600;
  color: var(--workspace-text);
  border-left: 3px solid var(--workspace-accent);
  padding-left: 8px;
}

.filter-group {
  margin-bottom: 15px;
}

.filter-group label {
  display: block;
  margin-bottom: 7px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.filter-group input,
.filter-group select {
  width: 100%;
  height: 35px;
  padding: 0 10px;
  background: var(--workspace-surface-raised);
  border: 1px solid var(--workspace-line);
  border-radius: 5px;
  font-size: 12px;
  color: var(--workspace-text);
  outline: none;
}

.filter-group input:focus,
.filter-group select:focus {
  border-color: var(--workspace-accent);
}

.filter-result {
  padding: 12px;
  background: var(--workspace-surface-soft);
  border-radius: 5px;
  font-size: 12px;
  color: var(--workspace-text-soft);
}

.filter-result div {
  margin-top: 5px;
}

.filter-result strong {
  font-size: 24px;
  color: var(--workspace-accent);
}

.section-divider {
  height: 1px;
  background: var(--workspace-surface-soft);
  margin: 20px 0;
}

.layer-option {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 11px 8px;
  margin-bottom: 5px;
  border: 1px solid transparent;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
}

.layer-option:hover {
  background: var(--workspace-surface-raised);
}

.layer-option.active {
  background: var(--workspace-surface-soft);
  border-color: var(--workspace-line-strong);
  color: var(--workspace-accent);
}

.layer-option input {
  margin: 0;
  accent-color: var(--workspace-accent);
}

.layer-symbol {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}

.panel-note {
  margin-top: 20px;
  padding: 10px;
  background: var(--workspace-surface-raised);
  border-radius: 4px;
  font-size: 11px;
  line-height: 1.8;
  color: var(--workspace-text-soft);
}
</style>
