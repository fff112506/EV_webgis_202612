
<script setup>
defineProps({
  title: {
    type: String,
    required: true
  },
  value: {
    type: [Number, String],
    default: '—'
  },
  unit: {
    type: String,
    default: ''
  },
  color: {
    type: String,
    default: 'var(--workspace-accent)'
  },
  description: {
    type: String,
    default: ''
  }
})
</script>

<template>
  <div class="stat-card">
    <div class="stat-title">{{ title }}</div>

    <div class="stat-value" :style="{ color }">
      {{ value }}
      <span class="stat-unit">{{ unit }}</span>
    </div>

    <div v-if="description" class="stat-description">
      {{ description }}
    </div>
  </div>
</template>

<style scoped>
.stat-card {
  padding: 13px;
  background: var(--workspace-surface-raised);
  border: 1px solid var(--workspace-line);
  border-radius: 6px;
  min-width: 0;
}

.stat-title {
  font-size: 12px;
  color: var(--workspace-text-soft);
  margin-bottom: 9px;
}

.stat-value {
  font-size: 24px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.stat-unit {
  font-size: 11px;
  font-weight: 400;
  color: var(--workspace-text-soft);
}

.stat-description {
  font-size: 10px;
  color: var(--workspace-text-soft);
  margin-top: 7px;
  line-height: 1.5;
}
</style>
