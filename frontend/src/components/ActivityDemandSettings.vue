<script setup>
const form = defineModel({ required: true })
defineProps({ disabled: Boolean })
const names = { residential: '居住', work: '工作', leisure: '消费休闲', services: '医疗／办事／交通到访' }
const presets = {
  weekday: { residential: .4, work: .4, leisure: .1, services: .1 },
  weekend: { residential: .4, work: .05, leisure: .4, services: .15 },
  weekly_average: { residential: .4, work: 2.1/7, leisure: 1.3/7, services: .8/7 },
}
function changeScenario() { form.value.activity_shares = { ...presets[form.value.activity_scenario] } }
</script>
<template>
  <section class="activity-settings">
    <label>需求模式<select v-model="form.demand_model" :disabled="disabled"><option value="activity">居民＋POI活动分配</option><option value="resident_legacy">原居民需求模式（对照）</option></select></label>
    <template v-if="form.demand_model === 'activity'">
      <label>活动情景<select v-model="form.activity_scenario" @change="changeScenario"><option value="weekday">工作日份额</option><option value="weekend">周末份额</option><option value="weekly_average">周平均份额</option></select></label>
      <p>下列份额均为研究假设，可编辑，合计须为1。总量按日均估算，不额外乘5/7。</p>
      <template v-if="form.activity_shares"><label v-for="(name,key) in names" :key="key">{{name}}需求份额<input v-model.number="form.activity_shares[key]" type="number" min="0" max="1" step="any" required></label>
      <p :class="{ invalid: Math.abs(Object.values(form.activity_shares).reduce((a,b)=>a+Number(b),0)-1)>1e-8 }">份额合计：{{Object.values(form.activity_shares).reduce((a,b)=>a+Number(b),0).toFixed(4)}}（须为1）</p></template>
      <label>到访出行半径（米）<input v-model.number="form.activity_radius_m" type="number" min="500" max="20000" step="100" required></label>
      <label>距离衰减指数<input v-model.number="form.activity_distance_beta" type="number" min="0.5" max="4" step="0.1" required></label>
      <p>半径用于分配到访需求，与1公里充电站服务范围不同。范围内无目的地的份额保留在来源格。20次/km²/天沿用为对照起点，请对综合需求阈值做敏感性分析。</p>
    </template>
  </section>
</template>
<style scoped>
.activity-settings{border-bottom:1px solid #dce5d4;padding-bottom:12px}.activity-settings label{display:block;font-size:11px;margin:14px 0;color:#47623c}.activity-settings input,.activity-settings select{display:block;width:100%;padding:9px;margin-top:6px;border:1px solid #dce5d4;border-radius:5px;background:#fafcf8;color:#47623c}.activity-settings p{font-size:11px;line-height:1.7;color:#718368}.activity-settings .invalid{color:#b84b36}
</style>
