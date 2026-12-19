<script setup>
defineProps({ options: { type: Array, required: true }, label: { type: String, required: true } })
const selected = defineModel({ type: String, required: true })
</script>

<template>
  <nav class="analysis-mode-nav" :aria-label="label">
    <button v-for="option in options" :key="option.id" type="button"
            :aria-pressed="selected === option.id" @click="selected = option.id">{{ option.label }}</button>
  </nav>
</template>
