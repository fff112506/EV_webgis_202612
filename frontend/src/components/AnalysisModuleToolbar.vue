<script setup>
const props = defineProps({
  title: {type: String, required: true},
  embedded: Boolean,
  standaloneClass: String,
})

let target = null
if (props.embedded && window.parent !== window) {
  try {
    target = window.parent.document.getElementById('charging-module-tools')
  } catch {
    // Embedded pages on other origins keep their own heading and controls.
  }
}
</script>

<template>
  <Teleport v-if="target && $slots.default" :to="target">
    <div class="module-toolbar-tools" role="group" :aria-label="title + '操作'"><slot /></div>
  </Teleport>
  <header v-else-if="!target" class="analysis-module-heading" :class="standaloneClass">
    <h1>{{title}}</h1>
    <slot />
  </header>
</template>

<style scoped>
.analysis-module-heading {
  display: flex;
  flex: none;
  align-items: center;
  gap: 12px;
  min-width: 0;
  padding: 9px 16px;
  overflow-x: auto;
  white-space: nowrap;
}
.analysis-module-heading h1 {
  flex: none;
  margin: 0;
  color: var(--workspace-text);
  font-size: 22px;
  line-height: 1.3;
}
</style>
