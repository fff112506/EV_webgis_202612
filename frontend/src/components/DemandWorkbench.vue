<script setup>
import { ref } from 'vue'
import AnalysisModuleToolbar from './AnalysisModuleToolbar.vue'
import AnalysisModeNav from './AnalysisModeNav.vue'
import DemandAnalysis from './DemandAnalysis.vue'
import { analysisAddress, analysisTitles, sampleTitle, supplyTitle } from '../analysis-navigation.js'
import './gis-workbench.css'

const props = defineProps({ embedded: Boolean, active: Boolean })
const emit = defineEmits(['open-sample'])
const mode = ref('basic')
const modes = [
  { id: 'basic', label: '基础数据分析' },
  { id: 'potential', label: '潜在需求分析' },
]
const shortcutLabel = `转到${supplyTitle} / ${sampleTitle}`
const shortcutUrl = analysisAddress('sample', props.embedded ? window.location.origin : undefined).href

function openSample(event) {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  emit('open-sample')
}
</script>

<template>
  <div class="demand-workbench" :class="{ 'demand-workbench--standalone': !embedded }">
    <AnalysisModuleToolbar v-if="active" :title="analysisTitles.hotspot" :embedded="embedded">
      <div class="analysis-workbench-nav">
        <AnalysisModeNav v-model="mode" :options="modes" label="充电需求分析功能" />
        <a class="demand-nav__shortcut" :href="shortcutUrl"
           :aria-label="'每日订单分布，' + shortcutLabel"
           :title="shortcutLabel" @click="openSample">每日订单分布 <span aria-hidden="true">↗</span></a>
      </div>
    </AnalysisModuleToolbar>
    <DemandAnalysis :mode="mode" />
  </div>
</template>
