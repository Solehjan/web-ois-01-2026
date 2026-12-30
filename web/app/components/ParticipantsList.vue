<script setup lang="ts">
import type { ParticipantItem } from '~/types/api'

const props = defineProps<{ eventId: number }>()

const { data: participants, status, error, refresh } = await useFetch<ParticipantItem[]>(
  () => `/bff/events/${props.eventId}/participants`,
  { server: false },
)

defineExpose({ refresh })
</script>

<template>
  <section class="participants">
    <h2>Участники ({{ participants?.length ?? 0 }})</h2>

    <p v-if="status === 'pending'" class="empty">Загружаем список участников…</p>
    <p v-else-if="error" class="form__error" role="alert">{{ apiErrorMessage(error) }}</p>
    <p v-else-if="!participants?.length" class="empty">Пока никто не записался.</p>
    <ol v-else class="participants__list">
      <li v-for="p in participants" :key="p.user_id">
        <span>{{ p.full_name }}</span>
        <span class="participants__time">{{ formatDateTime(p.created_at) }}</span>
      </li>
    </ol>
  </section>
</template>