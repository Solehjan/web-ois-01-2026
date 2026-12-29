<script setup lang="ts">
import type { Club, EventPage } from '~/types/api'

const route = useRoute()
const config = useRuntimeConfig()

const { data: club, error } = await useFetch<Club>(() => `/api/clubs/slug/${route.params.slug}`)

if (error.value || !club.value) {
  const notFound = error.value?.status === 404 || !club.value
  throw createError({
    status: notFound ? 404 : 502,
    statusText: notFound ? 'Not Found' : 'Bad Gateway',
    message: notFound ? 'Такого клуба нет' : 'Не удалось загрузить клуб',
    fatal: true,
  })
}

const { data: afisha } = await useFetch<EventPage>('/api/events', {
  query: computed(() => ({ club_id: club.value?.id, size: 100 })),
})

const clubDescription = computed(() =>
  club.value?.description || `Опубликованные мероприятия клуба «${club.value?.name}».`,
)

useSeoMeta({
  title: () => club.value?.name,
  description: clubDescription,
  ogTitle: () => (club.value ? `${club.value.name} · WEB-ОИС` : undefined),
  ogDescription: clubDescription,
  ogImage: `${config.public.siteUrl}/og-default.png`,
  ogUrl: () => `${config.public.siteUrl}/clubs/${route.params.slug}`,
  ogType: 'website',
  ogSiteName: 'WEB-ОИС',
  ogLocale: 'ru_RU',
  twitterCard: 'summary_large_image',
})
</script>

<template>
  <section v-if="club">
    <NuxtLink to="/" class="back">← Вся афиша</NuxtLink>
    <h1>{{ club.name }}</h1>
    <p v-if="club.description" class="club-desc">{{ club.description }}</p>

    <p v-if="!afisha?.items.length" class="empty">У клуба пока нет мероприятий</p>
    <div v-else class="grid">
      <EventCard v-for="event in afisha.items" :key="event.id" :event="event" />
    </div>
  </section>
</template>