<template>
  <div class="analysis-shell" :class="{'analysis-supply-shell': !embedded && activeView === 'supply-demand'}">
    <nav v-if="!embedded" class="analysis-tabs">
      <button type="button" :class="{ active: activeView === 'supply-demand' }" @click="activeView = 'supply-demand'">城市供需概览</button>
      <button type="button" :class="{ active: activeView === 'community' }" @click="activeView = 'community'">小区供需专题</button>
      <button type="button" :class="{ active: activeView === 'orders' }" @click="activeView = 'orders'">订单空间分析</button>
      <button
        type="button"
        :class="{ active: activeView === 'coverage' }"
        @click="activeView = 'coverage'"
      >
        服务范围分析
      </button>
      <button
        type="button"
        :class="{ active: activeView === 'hotspot' }"
        @click="activeView = 'hotspot'"
      >
        需求热点分析
      </button>
    </nav>

    <SupplyDemandView v-if="activeView === 'supply-demand'" :embedded="embedded" />
    <CommunityAnalysisView v-else-if="activeView === 'community'" :embedded="embedded" />
    <OrderSpatialView v-else-if="activeView === 'orders'" :embedded="embedded" />
    <SchemeComparisonView v-else-if="activeView === 'scheme-comparison'" />
    <CoverageView v-else-if="activeView === 'coverage'" />
    <DemandHotspotView v-else />
  </div>
</template>

<script setup>
import { defineAsyncComponent, onMounted, ref } from 'vue'

import CoverageView from './components/CoverageView.vue'
import DemandHotspotView from './components/DemandHotspotView.vue'
import SchemeComparisonView from './components/SchemeComparisonView.vue'
import SupplyDemandView from './components/SupplyDemandView.vue'

const CommunityAnalysisView = defineAsyncComponent(() => import('./community/CommunityAnalysisView.vue'))
const OrderSpatialView = defineAsyncComponent(() => import('./components/OrderSpatialView.vue'))
const query = new URLSearchParams(window.location.search)
const embedded = query.get('embed') === '1'
const requestedView = query.get('view')
const supportedViews = new Set(['coverage', 'hotspot', 'orders', 'scheme-comparison', 'supply-demand', 'community'])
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
