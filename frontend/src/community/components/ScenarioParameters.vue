<script setup>
const props = defineProps({
  modelValue: Object,
  stage: String,
  busy: Boolean
})

const emit = defineEmits([
  'update:modelValue', 'run', 'reset'
])

const groups = [
  {
    title: '车辆规模与充电需求',
    stage: 'demand',
    fields: [
      ['nev_per_household', '户均新能源汽车', 0, null, 0.01],
      ['bev_ratio', '纯电动汽车比例', 0, 1, 0.05],
      ['phev_ratio', '插混汽车比例', 0, 1, 0.05],
      ['bev_daily_distance', '纯电动车日均里程(km)', 0, null, 1],
      ['phev_daily_distance', '插混车日均里程(km)', 0, null, 1],
      ['bev_energy_consumption', '纯电动车百公里能耗', 0, null, 0.1],
      ['phev_energy_consumption', '插混车百公里能耗', 0, null, 0.1],
      ['phev_electric_ratio', '插混车纯电行驶比例', 0, 1, 0.05],
      ['charging_efficiency', '充电效率', 0.01, 1, 0.01],
      ['home_charging_preference', '居住地充电偏好', 0, 1, 0.05]
    ]
  },
  {
    title: '居住地充电供给',
    stage: 'supply',
    fields: [
      ['fixed_parking_ratio', '固定停车位比例', 0, 1, 0.05],
      ['installable_parking_ratio', '具备安装条件比例', 0, 1, 0.05],
      ['charger_installation_rate', '私人充电桩安装率', 0, 1, 0.05],
      ['private_charger_power', '私人充电桩功率(kW)', 0, null, 0.5],
      ['daily_charging_hours', '日均服务时间(h)', 0, 24, 0.5],
      ['charger_utilization', '服务能力折减系数', 0, 1, 0.05]
    ]
  },
  {
    title: '工作地充电供给与匹配',
    stage: 'supply',
    fields: [
      ['work_charger_power', '工作地充电桩功率(kW)', 0, null, 0.5],
      ['work_weekday_hours', '工作日服务时间(h)', 0, 24, 0.5],
      ['work_weekend_hours', '周末服务时间(h)', 0, 24, 0.5],
      ['work_charger_utilization', '工作地利用系数', 0, 1, 0.05],
      ['work_weekday_demand_share', '工作日充电意向比例', 0, 1, 0.05],
      ['work_weekend_demand_share', '周末充电意向比例', 0, 1, 0.05],
      ['work_capacity_access_ratio', '工作地容量可利用比例', 0, 1, 0.05]
    ]
  }
]

function update(key, value) {
  if (value === '') return

  const n = Number(value)
  if (!Number.isFinite(n)) return

  const next = { ...props.modelValue, [key]: n }

  if (key === 'bev_ratio') {
    next.phev_ratio = Number((1 - n).toFixed(8))
  }

  if (key === 'phev_ratio') {
    next.bev_ratio = Number((1 - n).toFixed(8))
  }

  emit('update:modelValue', next)
}
</script>

<template>
  <div class="parameters">
    <h3>情景参数设置</h3>
    <small>比例参数采用0—1表示</small>

    <form @submit.prevent="emit('run')">
      <details
        v-for="group in groups"
        :key="group.title"
        :open="group.stage === stage"
      >
        <summary>{{ group.title }}</summary>

        <label v-for="f in group.fields" :key="f[0]">
          <span>{{ f[1] }}</span>
          <input
            type="number"
            :value="modelValue?.[f[0]]"
            :min="f[2]"
            :max="f[3]"
            step="any"
            :disabled="busy"
            required
            @change="update(f[0], $event.target.value)"
          />
        </label>
      </details>

      <div class="actions">
        <button type="submit" :disabled="busy">
          {{ busy ? '正在测算…' : '执行测算' }}
        </button>

        <button
          type="button"
          :disabled="busy"
          @click="emit('reset')"
        >
          恢复默认
        </button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.parameters { padding: 12px; }
h3 { margin: 0 0 8px; font-size: 16px; }
details { margin: 14px 0; }
summary { cursor: pointer; font-weight: 600; }
label {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 10px 0;
  font-size: 12px;
}
input {
  width: 100%;
  box-sizing: border-box;
  padding: 7px;
  color: var(--workspace-text);
  background: var(--workspace-bg);
  border: 1px solid var(--workspace-line);
  border-radius: 4px;
}
.actions { display: flex; gap: 8px; }
button { padding: 8px; cursor: pointer; }
</style>