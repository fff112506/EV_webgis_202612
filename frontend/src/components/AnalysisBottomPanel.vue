<script setup>
import { useId } from 'vue'

const props = defineProps({
  title: { type: String, required: true },
  resizable: { type: Boolean, default: true },
  minimumHeight: { type: Number, default: 25 },
})
const open = defineModel('open', { type: Boolean, required: true })
const height = defineModel('height', { type: Number })
const contentId = useId()
let drag = null

function resize(heightPercent) {
  height.value = Math.round(Math.max(props.minimumHeight, Math.min(58, heightPercent)))
}
function currentHeight(handle, workspaceHeight) {
  return height.value ?? (100 * handle.parentElement.offsetHeight) / workspaceHeight
}
function resizeBy(event, delta) {
  const handle = event.currentTarget
  resize(currentHeight(handle, handle.closest('.gis-workspace').clientHeight) + delta)
}
function start(event) {
  const handle = event.currentTarget
  const workspaceHeight = handle.closest('.gis-workspace').clientHeight
  drag = { y: event.clientY, initial: currentHeight(handle, workspaceHeight), height: workspaceHeight }
  handle.setPointerCapture(event.pointerId)
}
function move(event) {
  if (drag) resize(drag.initial + (100 * (drag.y - event.clientY)) / drag.height)
}
</script>

<template>
  <section class="analysis-bottom bottom" :class="{ 'is-collapsed': !open }" :aria-label="title">
    <div v-if="open && resizable" class="analysis-bottom__resize" role="separator" aria-orientation="horizontal"
         aria-label="调整统计窗口高度" tabindex="0" :aria-valuenow="height" :aria-valuemin="minimumHeight" aria-valuemax="58"
         :aria-controls="contentId"
         @pointerdown="start" @pointermove="move" @lostpointercapture="drag = null"
         @keydown.up.prevent="resizeBy($event, 5)" @keydown.down.prevent="resizeBy($event, -5)"
         @keydown.home.prevent="resize(minimumHeight)" @keydown.end.prevent="resize(58)"></div>
    <header class="analysis-bottom__header">
      <h2>{{ title }}</h2>
      <div v-if="open && $slots.actions" class="analysis-bottom__actions"><slot name="actions" /></div>
      <button type="button" :aria-expanded="open" :aria-controls="contentId"
              :aria-label="(open ? '收起' : '展开') + title" @click="open = !open">
        {{ open ? '收起' : '展开' }} <span aria-hidden="true">{{ open ? '⌄' : '⌃' }}</span>
      </button>
    </header>
    <div v-show="open" :id="contentId" class="analysis-bottom__body"><slot /></div>
  </section>
</template>
