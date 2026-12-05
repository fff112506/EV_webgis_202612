<template>
  <div class="analysis-shell">
    <nav v-if="!embedded" class="analysis-tabs">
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

    <SchemeComparisonView v-if="activeView === 'scheme-comparison'" />
    <CoverageView v-else-if="activeView === 'coverage'" />
    <DemandHotspotView v-else />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'

import CoverageView from './components/CoverageView.vue'
import DemandHotspotView from './components/DemandHotspotView.vue'
import SchemeComparisonView from './components/SchemeComparisonView.vue'

const query = new URLSearchParams(window.location.search)
const embedded = query.get('embed') === '1'
const requestedView = query.get('view')
const supportedViews = new Set(['coverage', 'hotspot', 'scheme-comparison'])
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
