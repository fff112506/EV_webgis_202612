<template>
  <div class="analysis-shell" :class="{
    'analysis-supply-shell': !embedded && activeView === 'supply-demand',
    'analysis-facilities-shell': isSupplyView(activeView),
    'analysis-community-shell': activeView === 'community',
  }">
    <nav v-if="!embedded" class="analysis-tabs">
      <button type="button" :class="{ active: activeView === 'supply-demand' }" @click="selectView('supply-demand')">城市充电供需平衡概览</button>
      <button type="button" :class="{ active: activeView === 'community' }" @click="selectView('community')">小区供需专题</button>
      <button type="button" :class="{ active: isSupplyView(activeView) }" @click="selectView('supply')">{{ analysisTitles.supply }}</button>
      <button
        type="button"
        :class="{ active: activeView === 'coverage' }"
        @click="selectView('coverage')"
      >
        充电设施空间可达性分析
      </button>
      <button
        type="button"
        :class="{ active: activeView === 'hotspot' }"
        @click="selectView('hotspot')"
      >
        充电需求分析
      </button>
    </nav>

    <SupplyDemandView v-if="activeView === 'supply-demand'" :embedded="embedded" />
    <CommunityAnalysisView v-else-if="activeView === 'community'" :embedded="embedded" />
    <OrderSpatialView v-else-if="activeView === 'station-map'" :embedded="embedded" />
    <SimulationView v-else-if="activeView === 'simulation'" :key="revision" :embedded="inPortal" />
    <SchemeComparisonView v-else-if="activeView === 'scheme-comparison'" :key="revision" />
    <Accessibility v-else-if="activeView === 'coverage'" :embedded="embedded" />
    <CoverageView v-else-if="activeView === 'legacy-coverage'" />
    <SupplyAnalysis v-if="supplyView" v-show="isSupplyView(activeView)" :active="isSupplyView(activeView)"
                    :mode="supplyView" :embedded="embedded" @change-view="selectView" />
    <DemandWorkbench v-if="demandVisited" v-show="activeView === 'hotspot'" :active="activeView === 'hotspot'"
                     :embedded="embedded" @open-sample="selectView('sample')" />
  </div>
</template>

<script setup>
import { defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { analysisTitles, canonicalAnalysisView, isSupplyView, setAnalysisAddress } from './analysis-navigation.js'

import CoverageView from './components/CoverageView.vue'
const Accessibility = defineAsyncComponent(() => import('./components/Accessibility.vue'))
const SupplyAnalysis = defineAsyncComponent(() => import('./components/SupplyAnalysis.vue'))
const DemandWorkbench = defineAsyncComponent(() => import('./components/DemandWorkbench.vue'))
import SchemeComparisonView from './components/SchemeComparisonView.vue'
import SupplyDemandView from './components/SupplyDemandView.vue'

const SimulationView = defineAsyncComponent(() => import('./components/SimulationView.vue'))
const CommunityAnalysisView = defineAsyncComponent(() => import('./community/CommunityAnalysisView.vue'))
const OrderSpatialView = defineAsyncComponent(() => import('./components/OrderSpatialView.vue'))
const query = new URLSearchParams(window.location.search)
const embedded = query.get('embed') === '1'
const inPortal = embedded && window.parent !== window
const supportedViews = new Set([...Object.keys(analysisTitles), 'legacy-coverage'])
const revision = ref(0)

function readAddress() {
  const params = new URLSearchParams(window.location.search)
  const requested = params.get('view')
  const view = requested === 'orders' && params.get('order-only') === '1'
    ? 'station-map' : canonicalAnalysisView(requested)
  return supportedViews.has(view) ? view : 'coverage'
}

const activeView = ref(readAddress())
const supplyView = ref(null)
const demandVisited = ref(false)

// Keep the two linked workspaces mounted after their first use. Only the active
// workspace contributes a heading and controls to the portal.
watch(activeView, (view) => {
  if (isSupplyView(view)) supplyView.value = view
  if (view === 'hotspot') demandVisited.value = true
}, { immediate: true })

function selectView(view) {
  if (activeView.value === view) return
  if (inPortal) {
    window.parent.postMessage({ type: 'charging-module-select', view }, window.location.origin)
  } else {
    activeView.value = view
    setAnalysisAddress(view)
  }
}

function syncFromPortal(event) {
  if (event.source !== window.parent || event.origin !== window.location.origin) return
  const { type, view, refresh } = event.data || {}
  if (type !== 'charging-module-route' || !supportedViews.has(view)) return
  activeView.value = view
  if (refresh) revision.value++
}

function restoreView() {
  activeView.value = readAddress()
}

onMounted(() => {
  if (inPortal) {
    window.addEventListener('message', syncFromPortal)
    window.parent.postMessage({ type: 'charging-module-ready' }, window.location.origin)
  } else {
    if (query.get('view') === 'orders' && activeView.value === 'sample') setAnalysisAddress('sample', true)
    window.addEventListener('popstate', restoreView)
  }
})
onUnmounted(() => {
  window.removeEventListener('message', syncFromPortal)
  window.removeEventListener('popstate', restoreView)
})
</script>
