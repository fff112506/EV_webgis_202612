<script setup>
import { ref, useId } from 'vue'

defineProps({ title: { type: String, required: true }, side: { type: String, default: 'left' } })
const open = ref(true)
const contentId = useId()
</script>

<template>
  <aside class="gis-float" :class="['gis-float--' + side, { 'is-collapsed': !open }]" :aria-label="title">
    <header class="gis-float__header">
      <h2>{{ title }}</h2>
      <div v-if="$slots.actions && open" class="gis-float__actions"><slot name="actions" /></div>
      <button type="button" class="gis-float__toggle" :aria-expanded="open" :aria-controls="contentId"
              :aria-label="(open ? '折叠' : '展开') + title" @click="open = !open">
        <span aria-hidden="true">{{ open ? (side === 'left' ? '‹' : '›') : (side === 'left' ? '›' : '‹') }}</span>
      </button>
    </header>
    <div v-show="open" :id="contentId" class="gis-float__body"><slot /></div>
  </aside>
</template>
