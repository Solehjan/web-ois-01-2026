<script setup lang="ts">
import type { EventFormPayload, EventFormValues } from '~/components/EventForm.vue'
import type { Club, EventItem, Room } from '~/types/api'

definePageMeta({ middleware: 'organizer' })
useSeoMeta({ title: 'Новое мероприятие', robots: 'noindex' })

const { data: options } = await useFetch<{ clubs: Club[], rooms: Room[] }>('/bff/event-form')

const onlyClub = options.value?.clubs.length === 1 ? options.value.clubs[0]!.id : null

const initial: EventFormValues = {
  title: '',
  description: '',
  club_id: onlyClub,
  room_id: null,
  date: '',
  start: '18:00',
  end: '20:00',
  capacity: 30,
}

const error = ref('')
const pending = ref(false)

async function submit(payload: EventFormPayload) {
  error.value = ''
  pending.value = true
  try {
    const created = await $fetch<EventItem>('/bff/events', {
      method: 'POST',
      body: payload,
    })
    await navigateTo(`/events/${created.id}`)
  }
  catch (e) {
    error.value = apiErrorMessage(e)
  }
  finally {
    pending.value = false
  }
}
</script>

<template>
  <EventForm
    heading="Новое мероприятие"
    :clubs="options?.clubs ?? []"
    :rooms="options?.rooms ?? []"
    :initial="initial"
    submit-label="Создать"
    pending-label="Создаём…"
    hint="Время — по Томску. После создания мероприятие уходит на модерацию."
    :pending="pending"
    :error="error"
    @submit="submit"
  />
</template>