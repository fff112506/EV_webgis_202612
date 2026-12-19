<script setup>
import { computed, ref } from 'vue'

const props = defineProps({modelValue: Object, defaults: Object, busy: Boolean, status: String, dayType: String})
const emit = defineEmits(['update:modelValue', 'run', 'reset'])
const scenario = ref('baseline')
const advancedEditing = ref(false)
let customDraft = null

const ratio = (key, label, hint, positive = false) => ({key, label, hint, percent: true, min: 0, max: 100, positive})
const amount = (key, label, max, hint) => ({key, label, min: 0, max, hint})
const workShares = [ratio('work_weekday_demand_share', '工作日工作地充电意向', '外部充电需求中倾向于在工作地充电的比例。'),
  ratio('work_weekend_demand_share', '周末工作地充电意向', '外部充电需求中倾向于在工作地充电的比例。')]
const common = [
  amount('nev_per_household', '户均新能源汽车', undefined, '用于估算小区新能源汽车数量，单位为辆/户。'),
  ratio('home_charging_preference', '居住地充电偏好', '日均总需求中优先在居住地充电的比例。'),
  ratio('charger_installation_rate', '私人充电桩安装率', '具备安装条件的车位中实际安装的比例。'),
]
const basic = computed(() => [...common, workShares[props.dayType === 'weekend' ? 1 : 0]])
const groups = [
  {title: '车辆与能耗', fields: [
    ratio('bev_ratio', '纯电动汽车占比'), ratio('phev_ratio', '插混汽车占比'),
    amount('bev_daily_distance', '纯电动车日均里程（km）'), amount('phev_daily_distance', '插混车日均里程（km）'),
    amount('bev_energy_consumption', '纯电动车百公里能耗（kWh）'), amount('phev_energy_consumption', '插混车百公里能耗（kWh）'),
    ratio('phev_electric_ratio', '插混车纯电行驶比例'), ratio('charging_efficiency', '充电效率', null, true),
  ]},
  {title: '居住地设施', fields: [
    ratio('fixed_parking_ratio', '固定停车位比例'), ratio('installable_parking_ratio', '具备安装条件的车位比例'),
    amount('private_charger_power', '私人充电桩功率（kW）'), amount('daily_charging_hours', '日均服务时间（小时）', 24),
    ratio('charger_utilization', '服务能力折减系数'),
  ]},
  {title: '工作地设施', fields: [
    amount('work_charger_power', '工作地充电桩功率（kW）'), amount('work_weekday_hours', '工作日服务时间（小时）', 24),
    amount('work_weekend_hours', '周末服务时间（小时）', 24), ratio('work_charger_utilization', '工作地利用系数'),
    ratio('work_capacity_access_ratio', '工作地容量可利用比例'),
  ]},
]
const allFields = [...common, ...workShares, ...groups.flatMap(group => group.fields)]
const ready = computed(() => Object.keys(props.defaults || {}).length > 0)
const validation = computed(() => {
  if (!ready.value) return ''
  for (const field of allFields) {
    const value = props.modelValue[field.key]
    const max = field.percent ? 1 : field.max
    if (!Number.isFinite(value) || value < field.min || (field.positive && value === 0) || (max != null && value > max)) {
      return `${field.label}超出允许范围或未填写。`
    }
  }
  if (Math.abs(props.modelValue.bev_ratio + props.modelValue.phev_ratio - 1) > 1e-8) return '纯电动汽车和插混汽车占比合计须为 100%。'
  return ''
})

function showValue(field) {
  const value = props.modelValue?.[field.key]
  return Number.isFinite(value) ? Number((field.percent ? value * 100 : value).toFixed(6)) : ''
}

function update(field, number) {
  const value = Number.isFinite(number) ? number / (field.percent ? 100 : 1) : null
  const next = {...props.modelValue, [field.key]: value}
  if (value != null && value >= 0 && value <= 1) {
    if (field.key === 'bev_ratio') next.phev_ratio = 1 - value
    if (field.key === 'phev_ratio') next.bev_ratio = 1 - value
  }
  emit('update:modelValue', next)
}

function changeScenario() {
  advancedEditing.value = false
  if (scenario.value === 'baseline') customDraft = {...props.modelValue}
  emit('update:modelValue', {...(scenario.value === 'baseline' ? props.defaults : customDraft || props.defaults)})
}

function reset() {
  customDraft = null
  scenario.value = 'baseline'
  advancedEditing.value = false
  emit('reset')
}
</script>

<template>
  <form class="parameters" novalidate @submit.prevent="!validation && ready && !busy && $emit('run')">
    <div class="parameter-body">
      <section class="setting-group">
        <h2>基础分析设置</h2>
        <slot />
      </section>
      <section class="setting-group">
        <h2>情景设置</h2>
        <label><span>分析情景</span>
          <select v-model="scenario" :disabled="busy || !ready" @change="changeScenario">
            <option value="baseline">基准情景</option><option value="custom">自定义情景</option>
          </select>
        </label>
        <p v-if="scenario === 'baseline'" class="hint">使用模型默认参数。选择自定义情景可调整关键假设。</p>
        <label v-for="f in scenario === 'custom' ? basic : []" :key="f.key">
          <span>{{f.label}}</span>
          <span class="field-input"><input type="number" step="any" :min="f.min" :max="f.max" :value="showValue(f)"
            :disabled="busy" @change="update(f, $event.target.valueAsNumber)"><span v-if="f.percent" aria-hidden="true">%</span></span>
          <small class="hint">{{f.hint}}</small>
        </label>
      </section>
      <details class="setting-group advanced">
        <summary>高级模型参数</summary>
        <label v-if="scenario === 'custom'" class="advanced-toggle">
          <input v-model="advancedEditing" type="checkbox" :disabled="busy">启用高级编辑
        </label>
        <p v-else class="hint">基准情景的高级参数为只读。</p>
        <section v-for="group in groups" :key="group.title" class="advanced-fields">
          <h3>{{group.title}}</h3>
          <label v-for="f in group.fields" :key="f.key">
            <span>{{f.label}}</span>
            <span class="field-input" v-if="advancedEditing"><input type="number" step="any" :min="f.min" :max="f.max"
              :value="showValue(f)" :disabled="busy" @change="update(f, $event.target.valueAsNumber)"><span v-if="f.percent" aria-hidden="true">%</span></span>
            <output v-else>{{showValue(f) === '' ? '暂无数据' : `${showValue(f)}${f.percent ? '%' : ''}`}}</output>
          </label>
        </section>
      </details>
    </div>
    <footer class="parameter-footer">
      <p class="parameter-status" role="status">{{validation || status}}</p>
      <div class="actions">
        <button type="submit" class="run" :disabled="busy || !ready || Boolean(validation)">{{busy ? '正在测算…' : '执行测算'}}</button>
        <button type="button" :disabled="busy || !ready" @click="reset">恢复默认</button>
      </div>
    </footer>
  </form>
</template>

<style scoped>
.parameters { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.parameter-body { flex: 1; min-height: 0; overflow: auto; scrollbar-width: thin; padding: 0 14px; }
.setting-group { border-bottom: 1px solid var(--workspace-line); padding: 14px 0; }
h2, summary { margin: 0 0 10px; font-size: 15px; font-weight: 700; }
summary { cursor: pointer; margin-bottom: 0; }
.parameters :deep(label) { display: grid; gap: 5px; margin: 9px 0 0; font-size: 13px; }
.hint, .parameter-status { color: var(--workspace-text-soft); font-size: 12px; line-height: 1.5; margin: 6px 0 0; }
.parameters :deep(select), input[type=number] { width: 100%; min-width: 0; min-height: 33px; padding: 4px 7px; color: inherit; background: var(--workspace-bg); border: 1px solid var(--workspace-line); border-radius: 5px; font: inherit; }
.field-input { display: flex; align-items: center; gap: 5px; }
.field-input > span { color: var(--workspace-text-soft); }
.advanced-fields h3 { font-size: 13px; margin: 12px 0 4px; color: var(--workspace-accent); }
.advanced-fields output { color: var(--workspace-text-soft); }
.parameters .advanced-toggle { display: flex; align-items: center; gap: 6px; }
.parameter-footer { flex: none; padding: 8px 12px 12px; border-top: 1px solid var(--workspace-line); }
.parameter-status { margin: 0 0 8px; }
.actions { display: grid; grid-template-columns: 1.1fr 1fr; gap: 6px; }
button { padding: 7px 4px; cursor: pointer; background: var(--workspace-bg-raised); color: inherit; border: 1px solid var(--workspace-line); border-radius: 5px; }
button.run { background: #14666e; color: #f2ffff; border-color: #36878d; font-weight: 650; }
button:disabled { opacity: .55; cursor: default; }
</style>
