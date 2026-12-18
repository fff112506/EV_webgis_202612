<script setup>
import ScenarioWorkbench from './views/ScenarioWorkbench.vue'

defineProps({ embedded: Boolean })
</script>

<template>
  <section
    class="community-analysis"
    :class="{ standalone: !embedded }"
  >
    <ScenarioWorkbench />
  </section>
</template>

<style scoped>
.community-analysis {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  min-height: 0;
  overflow: hidden;
  box-sizing: border-box;
  background: var(--workspace-bg);
  color: var(--workspace-text);
  color-scheme: dark;
}

.standalone {
  padding-top: 64px;
}
</style>