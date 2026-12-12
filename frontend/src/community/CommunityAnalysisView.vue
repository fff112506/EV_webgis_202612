<script setup>
import { ref } from 'vue'

import CommunityProfile from './views/CommunityProfile.vue'
import ChargingBalance from './views/ChargingBalance.vue'
import SpatialDiagnosis from './views/SpatialDiagnosis.vue'

defineProps({ embedded: Boolean })

const activeView = ref('profile')
const views = [
  { id: 'profile', label: '小区画像', component: CommunityProfile },
  { id: 'balance', label: '充电供需测算', component: ChargingBalance },
  { id: 'diagnosis', label: '时空供需诊断', component: SpatialDiagnosis },
]
</script>

<template>
  <section class="community-analysis" :class="{ standalone: !embedded }">
    <nav class="community-navigation" aria-label="小区供需专题">
      <button
        v-for="view in views"
        :key="view.id"
        type="button"
        :aria-pressed="activeView === view.id"
        @click="activeView = view.id"
      >{{ view.label }}</button>
    </nav>
    <div class="community-content">
      <component :is="views.find(view => view.id === activeView).component" />
    </div>
  </section>
</template>

<style scoped>
.community-analysis {
  --community-primary: color-mix(in srgb, var(--workspace-accent) 42%, var(--workspace-surface));
  --community-warning-bg: color-mix(in srgb, var(--workspace-orange) 13%, var(--workspace-surface));
  --community-warning-line: color-mix(in srgb, var(--workspace-orange) 32%, var(--workspace-surface));
  --community-success-bg: color-mix(in srgb, var(--workspace-green) 13%, var(--workspace-surface));
  --community-success-line: color-mix(in srgb, var(--workspace-green) 32%, var(--workspace-surface));
  --community-danger-bg: color-mix(in srgb, var(--workspace-red) 13%, var(--workspace-surface));
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow: hidden;
  background: var(--workspace-bg);
  color: var(--workspace-text);
  color-scheme: dark;
  scrollbar-color: color-mix(in srgb, var(--workspace-text-soft) 38%, var(--workspace-surface)) var(--workspace-bg);
}

.standalone { padding-top: 64px; }

.community-navigation {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
  overflow-x: auto;
  padding: 8px 16px;
  background: var(--workspace-bg-raised);
  border-bottom: 1px solid var(--workspace-line);
}

.community-navigation button {
  padding: 8px 13px;
  border: 1px solid transparent;
  border-radius: 4px;
  color: var(--workspace-text-soft);
  background: transparent;
  font: inherit;
  white-space: nowrap;
  cursor: pointer;
}

.community-navigation button:hover {
  background: var(--workspace-surface-raised);
  color: var(--workspace-text);
}

.community-navigation button[aria-pressed="true"] {
  border-color: var(--workspace-line-strong);
  background: var(--workspace-accent-soft);
  color: var(--workspace-accent);
}

.community-content {
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow: auto;
}

.community-analysis :deep(:focus-visible) {
  outline: 2px solid var(--workspace-accent);
  outline-offset: 2px;
}

.community-analysis :deep(:where(.diagnosis-page aside, .timeline) button) {
  border: 1px solid var(--workspace-line);
  border-radius: 4px;
  background: var(--workspace-surface-raised);
  color: var(--workspace-text);
}

.community-analysis :deep(:where(.diagnosis-page aside, .timeline) button:hover) {
  border-color: var(--workspace-line-strong);
  color: var(--workspace-accent);
}

.community-analysis :deep(input:is([type="range"], [type="checkbox"], [type="radio"])) {
  accent-color: var(--workspace-accent);
}

.community-analysis :deep(.ol-control),
.community-analysis :deep(.ol-control button) {
  background: var(--workspace-surface);
  color: var(--workspace-text);
}

.community-analysis :deep(.ol-control button:hover) {
  color: var(--workspace-accent);
}
</style>
