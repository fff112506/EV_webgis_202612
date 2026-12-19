<script setup>
import ScenarioWorkbench from './views/ScenarioWorkbench.vue'

defineProps({ embedded: Boolean })
</script>

<template>
  <section class="community-analysis">
    <ScenarioWorkbench :embedded="embedded" />
  </section>
</template>

<style scoped>
.community-analysis {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  box-sizing: border-box;
  background: var(--workspace-bg);
  color: var(--workspace-text);
  color-scheme: dark;
}

:global(.analysis-community-shell) {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  min-height: 0;
  overflow: hidden;
}

:global(.analysis-community-shell > .analysis-tabs) {
  position: static;
  flex: none;
  overflow-x: auto;
  white-space: nowrap;
  transform: none;
  border-radius: 0;
}
</style>
