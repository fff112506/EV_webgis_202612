<script setup>
defineProps({ result: Object, selected: Object })
const names = { residential: '居住分配', work: '工作到访', leisure: '消费休闲到访', services: '其他服务到访' }
const n = value => value == null ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
</script>
<template>
  <section v-if="result?.activity_model" class="activity-evidence">
    <h2>{{selected?'本格需求构成':'活动需求与总量核验'}}</h2>
    <p>单位：次/天；居民与到访分配同一份日均需求，不重复新增。</p>
    <p>本次活动 POI 搜索半径 {{n(result.activity_model.radius_m / 1000)}} 公里；{{result.network ? '到站驾车阈值 '+n(result.network.drive_time_minutes)+' 分钟。' : '到站距离采用旧版口径。'}}</p>
    <template v-if="selected && selected.status!=='water'">
      <dl><template v-for="(name,key) in names" :key="key"><dt>{{name}}</dt><dd>{{n(selected['demand_'+key])}}</dd></template><dt>保留在来源格的未分配份额</dt><dd>{{n(selected.retained_at_origin)}}</dd><dt>本格综合需求</dt><dd>{{n(selected.demand)}}</dd><dt>已知分量合计</dt><dd>{{n(selected.allocated_known_demand)}}</dd></dl>
      <p v-if="selected.demand_complete===false">本格源人口缺失，已知分量仅为下界，总需求仍为数据不足。</p>
      <p>目的地代理：工作 {{selected.activity_poi_counts?.work||0}}，消费 {{selected.activity_poi_counts?.leisure||0}}，其他 {{selected.activity_poi_counts?.services||0}}。</p>
    </template>
    <template v-else-if="!selected">
      <dl><dt>来源公共需求总量</dt><dd>{{n(result.activity_model.origin_public_demand)}}</dd><dt>已分配已知总量</dt><dd>{{n(result.activity_model.allocated_known_demand)}}</dd><dt>守恒误差</dt><dd>{{n(result.activity_model.conservation_error)}}</dd><dt>分到人口缺失格的已知量</dt><dd>{{n(result.activity_model.allocated_to_missing_population_grids)}}</dd><dt>缺目的地而留在来源格</dt><dd>{{n(result.activity_model.retained_at_origin)}}</dd><dt>原始POI／目的地代理</dt><dd>{{n(result.activity_model.source_poi_count)}}／{{n(result.activity_model.destination_proxy_count)}}</dd></dl>
      <p v-for="(name,key) in names" :key="key">{{name}}：{{n(result.activity_model.shares[key]*100)}}%；已知分量 {{n(result.statistics.demand_components?.[key])}}次/天。</p>
      <p>同类100米POI单元等吸引力，停车场不额外加需求。{{result.district.id===0?'各区需求在武汉全域内统一分配。':result.network?'上方总量按所选区及周边3公里核验，分项统计仅覆盖所选区。':'旧任务仅在所选区内分配。'}}</p>
      <p>现有POI带有站点关联字段，可能偏向已建站周边；未收录POI不等于没有到访需求，需核验数据覆盖。</p>
    </template>
  </section>
</template>
<style scoped>
.activity-evidence{padding:16px 0;border-bottom:1px solid var(--workspace-line)}.activity-evidence h2{font-size:12px}.activity-evidence p{font-size:11px;line-height:1.7;color:var(--workspace-text-soft)}.activity-evidence dl{display:grid;grid-template-columns:1fr 1fr;gap:10px;font-size:11px}.activity-evidence dd{margin:0;text-align:right}
</style>
