<script setup>
defineProps({
  items: { type: Array, required: true },
  selected: [String, Number],
  unit: { type: String, default: '' },
})
defineEmits(['select'])
</script>

<template>
  <ol class="analysis-ranking">
    <li v-for="(item, index) in items" :key="item.key">
      <button type="button" class="row" :aria-pressed="item.key === selected"
              @click="$emit('select', item.key)">
        <span class="analysis-ranking__rank">{{ index + 1 }}</span>
        <span>{{ item.label }}</span>
        <strong>{{ item.display }}<small v-if="item.value != null && unit"> {{ unit }}</small></strong>
        <span class="analysis-bar" aria-hidden="true"><i :style="{ width: item.percent + '%' }"></i></span>
      </button>
    </li>
  </ol>
</template>
