<script setup lang="ts">
const props = defineProps<{ eventId: number }>()

const viewers = ref<number | null>(null)
let source: EventSource | null = null

function closeStream() {
  if (source) {
    source.close()
    source = null
  }
}

onMounted(() => {
  source = new EventSource(`/api/live/events/${props.eventId}/viewers`)
  source.addEventListener('viewers', (message) => {
    const data = JSON.parse(message.data) as { viewers: number }
    viewers.value = data.viewers
  })
  window.addEventListener('pagehide', closeStream)
})

onBeforeUnmount(() => {
  window.removeEventListener('pagehide', closeStream)
  closeStream()
})
</script>

<template>
  <p v-if="viewers !== null" class="viewers">Сейчас смотрят: {{ viewers }}</p>
</template>