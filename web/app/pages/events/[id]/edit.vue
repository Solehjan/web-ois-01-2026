<script setup lang="ts">
import type { EventFormPayload, EventFormValues } from '~/components/EventForm.vue'
import type { Club, EventItem, Room } from '~/types/api'

definePageMeta({ middleware: 'organizer' })
useSeoMeta({ title: 'Изменение мероприятия', robots: 'noindex' })

const route = useRoute()
const user = useUser()

const [{ data: event, error: eventError }, { data: options }] = await Promise.all([
  useFetch<EventItem>(() => `/api/events/${route.params.id}`),
  useFetch<{ clubs: Club[], rooms: Room[] }>('/bff/event-form'),
])

if (eventError.value || !event.value) {
  const notFound = eventError.value?.status === 404 || eventError.value?.status === 422 || !event.value
  throw createError({
    status: notFound ? 404 : 502,
    statusText: notFound ? 'Not Found' : 'Bad Gateway',
    message: notFound ? 'Такого мероприятия нет' : 'Не удалось загрузить мероприятие',
    fatal: true,
  })
}

if (!canManageClub(user.value, event.value.club_id)) {
  throw createError({
    status: 403,
    statusText: 'Forbidden',
    message: 'Вы не можете изменять мероприятия этого клуба',
    fatal: true,
  })
}

const initial: EventFormValues = {
  title: event.value.title,
  description: event.value.description,
  club_id: event.value.club_id,
  room_id: event.value.room_id,
  date: toTomskDate(event.value.starts_at),
  start: toTomskTime(event.value.starts_at),
  end: toTomskTime(event.value.ends_at),
  capacity: event.value.capacity,
}

const error = ref('')
const pending = ref(false)

async function submit(payload: EventFormPayload) {
  error.value = ''
  pending.value = true
  try {
    await $fetch<EventItem>(`/bff/events/${event.value!.id}`, {
      method: 'PATCH',
      body: {
        title: payload.title,
        description: payload.description,
        room_id: payload.room_id,
        starts_at: payload.starts_at,
        ends_at: payload.ends_at,
        capacity: payload.capacity,
      },
    })
    await navigateTo(`/events/${event.value!.id}`)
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
  <div v-if="event">
    <NuxtLink :to="`/events/${event.id}`" class="back">← Назад к мероприятию</NuxtLink>
    <EventForm
      heading="Изменить мероприятие"
      :clubs="options?.clubs ?? [event.club]"
      :rooms="options?.rooms ?? []"
      :initial="initial"
      club-disabled
      submit-label="Сохранить"
      pending-label="Сохраняем…"
      hint="Время — по Томску."
      :pending="pending"
      :error="error"
      @submit="submit"
    />
  </div>
</template>