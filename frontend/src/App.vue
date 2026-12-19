<template>
  <div class="analysis-shell" :class="{'analysis-supply-shell': !embedded && activeView === 'supply-demand'}">
    <nav v-if="!embedded" class="analysis-tabs">
      <button type="button" :class="{ active: activeView === 'supply-demand' }" @click="activeView = 'supply-demand'">城市充电供需平衡概览</button>
      <button type="button" :class="{ active: activeView === 'community' }" @click="activeView = 'community'">小区供需专题</button>
      <button type="button" :class="{ active: activeView === 'supply' || activeView === 'sample' }" @click="activeView = 'supply'">充电设施供给分析</button>
      <button
        type="button"
        :class="{ active: activeView === 'coverage' }"
        @click="activeView = 'coverage'"
      >
        充电设施空间可达性分析
      </button>
      <button
        type="button"
        :class="{ active: activeView === 'hotspot' }"
        @click="activeView = 'hotspot'"
      >
        充电需求分析
      </button>
    </nav>

    <SupplyDemandView v-if="activeView === 'supply-demand'" :embedded="embedded" />
    <CommunityAnalysisView v-else-if="activeView === 'community'" :embedded="embedded" />
    <OrderSpatialView v-else-if="activeView === 'orders'" :embedded="embedded" />
    <SimulationView v-else-if="activeView === 'simulation'" />
    <SchemeComparisonView v-else-if="activeView === 'scheme-comparison'" />
    <Accessibility v-else-if="activeView === 'coverage'" />
    <CoverageView v-else-if="activeView === 'legacy-coverage'" />
    <SupplyAnalysis v-else-if="['supply','sample'].includes(activeView)" :key="activeView" :initial="activeView" />
    <DemandAnalysis v-else :embedded="embedded" @orders="activeView = 'sample'" />
  </div>
</template>

<script setup>
import { defineAsyncComponent, onMounted, ref } from 'vue'

import CoverageView from './components/CoverageView.vue'
const Accessibility = defineAsyncComponent(() => import('./components/Accessibility.vue'))
const SupplyAnalysis = defineAsyncComponent(() => import('./components/SupplyAnalysis.vue'))
const DemandAnalysis = defineAsyncComponent(() => import("./components/DemandAnalysis.vue"))
import SchemeComparisonView from './components/SchemeComparisonView.vue'
import SupplyDemandView from './components/SupplyDemandView.vue'

const SimulationView = defineAsyncComponent(() => import('./components/SimulationView.vue'))
const CommunityAnalysisView = defineAsyncComponent(() => import('./community/CommunityAnalysisView.vue'))
const OrderSpatialView = defineAsyncComponent(() => import('./components/OrderSpatialView.vue'))
const query = new URLSearchParams(window.location.search)
const embedded = query.get('embed') === '1'
const requestedView = query.get('view')
const supportedViews = new Set(['legacy-coverage','supply','sample','simulation', 'coverage', 'hotspot', 'orders', 'scheme-comparison', 'supply-demand', 'community'])
const activeView = ref(supportedViews.has(requestedView) ? requestedView : 'coverage')

onMounted(() => {
  if (embedded && window.parent !== window) {
    window.parent.postMessage(
      { type: 'charging-module-ready', view: activeView.value },
      '*',
    )
  }
})
</script>
