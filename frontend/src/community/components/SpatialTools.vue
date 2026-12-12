<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
const props=defineProps({dayType:String})
const emit=defineEmits(['toggle','start','clear','result'])
const mode=ref('buffer'), radius=ref(800), result=ref(null), error=ref(''), busy=ref(false), geometry=ref(null), expanded=ref(false)
const layers=[['wh_district','行政区'],['cWH_road','道路'],['WHwater','水体'],['cWH_buildings','建筑'],['charging_poi','充电POI']]
const active=ref(''), drawing=ref(false)
const visibility=ref({wh_district:true,WHwater:true,cWH_road:false,cWH_buildings:false,charging_poi:false})
const choices=[['layers','▱','图层管理'],['buffer','◎','缓冲分析'],['region','⬠','区域分析'],['coverage','▦','覆盖诊断']]
function choose(id){if(id!=='layers' && mode.value!==id){clear();mode.value=id}active.value=id;expanded.value=false}
let controller
function clear(){drawing.value=false;controller?.abort();busy.value=false;result.value=null;geometry.value=null;error.value='';emit('clear')}
function start(){clear();drawing.value=true;active.value='';expanded.value=false;emit('start',mode.value)}
async function run(g){
 drawing.value=false;expanded.value=false;active.value='';geometry.value=g;controller?.abort();const c=controller=new AbortController();busy.value=true;error.value='';result.value=null
 try{
 const r=await fetch('/api/community/spatial/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode:mode.value,geometry:g,radius:radius.value,day_type:props.dayType}),signal:c.signal});const data=await r.json();if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'参数错误');if(!c.signal.aborted){result.value=data;emit('result',data)}
 }catch(e){if(!c.signal.aborted)error.value=e.message}finally{if(!c.signal.aborted)busy.value=false}
}
watch(()=>props.dayType,()=>{if(geometry.value)run(geometry.value)})

onBeforeUnmount(()=>controller?.abort())
defineExpose({run})
</script>
<template>
<div class="tools">
 <div class="bar"><button class="launch" @click="expanded=!expanded;active=''" :aria-expanded="expanded">◈　空间分析 <span>{{expanded?'‹':'›'}}</span></button>
 <Transition><div v-if="expanded" class="ribbon"><button v-for="[id,icon,name] in choices" :key="id" @click="choose(id)"><b>{{icon}}</b>{{name}}</button><button @click="clear();expanded=false;active=''">× 清除</button></div></Transition></div>
 <div v-if="active==='layers'" class="panel"><header>基础图层 <button @click="active=''">×</button></header><label v-for="[id,name] in layers" :key="id" class="layer"><input type="checkbox" v-model="visibility[id]" @change="emit('toggle',id,visibility[id])">{{name}}<small v-if="id==='cWH_buildings'">放大后显示</small></label></div>
 <div v-else-if="active" class="panel"><header>{{choices.find(x=>x[0]===active)?.[2]}} <button @click="active=''">×</button></header><label>服务半径 <strong>{{radius}} m</strong><input class="range" type="range" v-model.number="radius" min="100" max="3000" step="100"></label><div class="actions"><button class="primary" @click="start">开始绘制</button><button :disabled="!geometry||busy" @click="run(geometry)">重新计算</button></div><small>选点或双击结束多边形。范围独立于属性筛选。</small></div>
 <div v-if="drawing" class="notice">{{mode==='buffer'?'点击地图选择中心':'绘制多边形，双击结束'}} <button @click="clear">取消</button></div>
 <div v-if="busy||error" class="notice">{{busy?'正在进行空间计算…':error}}</div>
 <div v-if="result && !active && !expanded" class="result-card"><header>空间分析结果 <button @click="clear">×</button></header><div v-if="result" class="results"><strong>实时空间查询结果</strong><div>范围面积：{{Number(result.area_km2).toFixed(2)}} km²</div><div>设施位置：{{result.facility_count}} 处</div><div>小区：{{result.community_count}}（有效 {{result.valid_count}}）</div><div>覆盖率：{{result.valid_count?(100*result.covered_count/result.valid_count).toFixed(2)+'%':'无有效数据'}}</div><div>未覆盖：{{result.uncovered_count}} 个</div><div v-for="[k,n] in [['total_demand','总需求'],['home_supply','居住地承担'],['work_served','工作地承担'],['public_demand','公共剩余需求'],['uncovered_demand','未覆盖公共需求']]" :key="k">{{n}}：{{result[k]==null?'无数据':Number(result[k]).toFixed(2)}} kWh/日</div><small>绿：覆盖；红：未覆盖；灰：无数据；蓝：设施。直线距离覆盖不代表容量满足。</small></div>
<div class="actions"><button @click="active=mode">调整参数</button><button @click="clear">清除结果</button></div></div>
</div>
</template>
<style scoped>
.tools{position:absolute;top:12px;left:48px;right:85px;z-index:20;font-size:13px;color:var(--workspace-text);pointer-events:none}.tools>*{pointer-events:auto;width:fit-content;max-width:100%}.bar,.ribbon,.actions{display:flex;align-items:center;gap:6px}.bar{flex-wrap:wrap}.ribbon,.panel,.result-card,.notice{background:var(--workspace-surface);border:1px solid var(--workspace-line);border-radius:12px;box-shadow:0 5px 20px rgba(0, 0, 0, .28)}.ribbon{padding:5px;flex-wrap:wrap}.ribbon button{border:0;display:flex;align-items:center;gap:5px;white-space:nowrap}.ribbon b{font-size:19px;color:var(--workspace-accent)}.panel,.result-card{margin-top:10px;padding:14px;width:270px;max-height: min(340px, 48vh);overflow:auto}.notice{margin-top:10px;padding:9px 12px}.layer{display:flex;align-items:center;gap:8px;padding:6px 0}.layer small{margin-left:auto}.range{display:block;width:100%;accent-color:var(--workspace-accent);margin:12px 0}.actions{margin:10px 0;flex-wrap:wrap}header{display:flex;justify-content:space-between;align-items:center;font-weight:700;margin-bottom:10px}header button{border:0;padding:2px 7px;font-size:18px}button{font:inherit;color:var(--workspace-text);background:var(--workspace-surface);border:1px solid var(--workspace-line);border-radius:7px;padding:8px 10px;cursor:pointer}button:hover{background:var(--workspace-accent-soft)}button:disabled{opacity:.45;cursor:default}.launch,.primary{background:var(--community-primary);color:white;border:0;font-weight:600}.launch{padding:12px 16px;box-shadow:0 4px 14px rgba(0, 0, 0, .28)}.launch:hover,.primary:hover{background:var(--workspace-accent-soft)}.launch span{margin-left:8px}.results{line-height:1.8;font-size:12px}.results>strong{display:none}small{display:block;color:var(--workspace-text-soft);font-size:11px}.v-enter-active,.v-leave-active{transition:opacity .16s,transform .16s}.v-enter-from,.v-leave-to{opacity:0;transform:translateX(-8px)}
</style>
