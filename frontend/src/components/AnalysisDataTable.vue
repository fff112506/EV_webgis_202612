<script setup>
defineProps({
  columns: { type: Array, required: true },
  rows: { type: Array, required: true },
  label: { type: String, required: true },
})
</script>

<template>
  <table class="analysis-data-table" :aria-label="label">
    <thead><tr><th v-for="column in columns" :key="column.key" scope="col">{{ column.label }}</th></tr></thead>
    <tbody>
      <tr v-for="row in rows" :key="row.key">
        <th scope="row"><slot name="row-label" :row="row">{{ row.label }}</slot></th>
        <td v-for="column in columns.slice(1)" :key="column.key">
          <slot :name="column.key" :row="row" :value="row[column.key]">{{ row[column.key] ?? '—' }}</slot>
        </td>
      </tr>
    </tbody>
  </table>
</template>
