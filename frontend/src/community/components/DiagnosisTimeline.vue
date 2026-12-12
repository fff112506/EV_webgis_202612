<script setup>
import {
  ref,
  watch,
  onBeforeUnmount,
  onDeactivated
} from 'vue'

// ========================================
// 1. 组件属性与事件
// ========================================

const props = defineProps({
  hour: Number
})

const emit = defineEmits([
  'update:hour'
])

// ========================================
// 2. 播放控制与定时器
// ========================================

const playing = ref(false)
let timer = null

watch(playing, value => {
  clearInterval(timer)

  if (value) {
    timer = setInterval(() => {
      emit('update:hour', (props.hour + 1) % 24)
    }, 1500)
  }
})

onDeactivated(() => {
  playing.value = false
  clearInterval(timer)
})

onBeforeUnmount(() => {
  clearInterval(timer)
})
</script>

<template>
  <div class="timeline">

    <button @click="playing = !playing">
      {{ playing ? '暂停' : '播放' }}
    </button>

    <strong>
      {{ String(hour).padStart(2, '0') }}:00
    </strong>

    <input
      type="range"
      min="0"
      max="23"
      step="1"
      :value="hour"
      @input="$emit('update:hour', Number($event.target.value))"
    >

    <span>23:00</span>

  </div>
</template>

<style scoped>
.timeline {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  background: var(--workspace-surface);
  border-radius: 6px;
}

.timeline input {
  flex: 1;
  min-width: 40px;
}

.timeline button {
  padding: 6px 12px;
  cursor: pointer;
}
</style>