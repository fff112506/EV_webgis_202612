<script setup>
import {
  DIAGNOSIS_TYPES,
  DIAGNOSIS_LAYERS
} from '../utils/diagnosisModel.js'

// ========================================
// 1. 组件属性与事件
// ========================================

const props = defineProps([
  'filters',
  'dayType',
  'districts',
  'activeLayer',
  'count'
])

const emit = defineEmits([
  'update:filters',
  'update:dayType',
  'update:activeLayer',
  'reset'
])

// ========================================
// 2. 筛选条件与图层分组配置
// ========================================

const groups = [
  ...new Set(DIAGNOSIS_LAYERS.map(layer => layer.group))
]

const ranges = [
  ['all', '全部'],
  ['below40', '低于40%'],
  ['40_60', '40%—低于60%'],
  ['60_80', '60%—低于80%'],
  ['above80', '80%及以上'],
  ['unknown', '未知']
]

function change(key, value) {
  emit('update:filters', {
    ...props.filters,
    [key]: value
  })
}
</script>

<template>
  <section class="filters">

    <h3>分析条件</h3>

    <label>
      日期类型
      <select
        :value="dayType"
        @change="$emit('update:dayType', $event.target.value)"
      >
        <option value="weekday">工作日</option>
        <option value="weekend">周末</option>
      </select>
    </label>

    <label>
      小区名称
      <input
        :value="filters.keyword"
        placeholder="搜索小区"
        @input="change('keyword', $event.target.value)"
      >
    </label>

    <label>
      行政区
      <select
        :value="filters.district"
        @change="change('district', $event.target.value)"
      >
        <option value="all">全部</option>
        <option
          v-for="d in districts"
          :key="d.district_id"
          :value="d.district_id"
        >
          {{ d.district_name }}
        </option>
      </select>
    </label>

    <label>
      诊断类型
      <select
        :value="filters.diagnosis"
        @change="change('diagnosis', $event.target.value)"
      >
        <option value="all">全部</option>
        <option
          v-for="d in DIAGNOSIS_TYPES"
          :key="d.value"
          :value="d.value"
        >
          {{ d.label }}
        </option>
      </select>
    </label>

    <label>
      公共依赖度
      <select
        :value="filters.dependency"
        @change="change('dependency', $event.target.value)"
      >
        <option
          v-for="d in ranges"
          :key="d[0]"
          :value="d[0]"
        >
          {{ d[1] }}
        </option>
      </select>
    </label>

    <button @click="$emit('reset')">
      重置筛选
    </button>

    <p>筛选小区：{{ count }}</p>

    <h3>专题图层</h3>

    <label
      v-for="g in groups"
      :key="g"
    >
      {{ g }}
      <select
        :value="
          DIAGNOSIS_LAYERS.find(l => l.value === activeLayer)?.group === g
            ? activeLayer
            : ''
        "
        @change="$emit('update:activeLayer', $event.target.value)"
      >
        <option value="" disabled>选择图层</option>
        <option
          v-for="l in DIAGNOSIS_LAYERS.filter(l => l.group === g)"
          :key="l.value"
          :value="l.value"
        >
          {{ l.label }}
        </option>
      </select>
    </label>

  </section>
</template>

<style scoped>
.filters {
  padding: 12px;
}

label {
  display: block;
  margin: 10px 0;
  font-size: 13px;
}

select,
input {
  display: block;
  width: 100%;
  box-sizing: border-box;
  padding: 7px;
  margin-top: 4px;
  border: 1px solid var(--workspace-line);
  border-radius: 4px;
  background: var(--workspace-surface);
}

button {
  padding: 7px 12px;
  cursor: pointer;
}

h3 {
  font-size: 15px;
  color: var(--workspace-text);
}
</style>