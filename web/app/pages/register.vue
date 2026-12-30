<script setup lang="ts">
import type { User } from '~/types/api'

const route = useRoute()
const user = useUser()

const fullName = ref('')
const email = ref('')
const password = ref('')
const pending = ref(false)
const registeredNeedsLogin = ref(false)
const generalError = ref('')
const fieldErrors = reactive({
  full_name: '',
  email: '',
  password: '',
})

const next = computed(() => {
  const value = String(route.query.next ?? '/')
  return value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/\\') ? value : '/'
})

function resetErrors() {
  generalError.value = ''
  registeredNeedsLogin.value = false
  fieldErrors.full_name = ''
  fieldErrors.email = ''
  fieldErrors.password = ''
}

function handleError(e: unknown) {
  const err = e as { status?: number, statusCode?: number, data?: { detail?: unknown, registered?: boolean } }
  const status = err?.status ?? err?.statusCode
  const detail = err?.data?.detail

  if (err?.data?.registered) {
    registeredNeedsLogin.value = true
    generalError.value = typeof detail === 'string'
      ? detail
      : 'Учётная запись создана, но автоматически войти не удалось.'
    return
  }

  if (status === 409) {
    fieldErrors.email = 'Этот email уже зарегистрирован'
    return
  }

  if (status === 422 && Array.isArray(detail)) {
    let matched = false
    for (const item of detail) {
      const loc = (item as { loc?: unknown[] }).loc
      const field = Array.isArray(loc) ? String(loc[loc.length - 1] ?? '') : ''
      if (field === 'password') {
        fieldErrors.password = 'Пароль — не короче 15 символов'
        matched = true
      }
      else if (field === 'email') {
        fieldErrors.email = 'Проверьте адрес почты'
        matched = true
      }
      else if (field === 'full_name') {
        fieldErrors.full_name = 'Имя — не короче 2 символов'
        matched = true
      }
    }
    if (matched) return
  }

  generalError.value = apiErrorMessage(e)
}

async function submit() {
  resetErrors()
  pending.value = true
  try {
    user.value = await $fetch<User>('/bff/register', {
      method: 'POST',
      body: {
        full_name: fullName.value,
        email: email.value,
        password: password.value,
      },
    })
    await navigateTo(next.value)
  }
  catch (e) {
    handleError(e)
  }
  finally {
    pending.value = false
  }
}

useSeoMeta({ title: 'Регистрация', robots: 'noindex' })
</script>

<template>
  <form class="form" @submit.prevent="submit">
    <h1>Регистрация</h1>

    <label class="field">
      <span>Имя и фамилия</span>
      <input v-model.trim="fullName" type="text" autocomplete="name" required minlength="2" maxlength="200">
      <p v-if="fieldErrors.full_name" class="field__error" role="alert">{{ fieldErrors.full_name }}</p>
    </label>

    <label class="field">
      <span>Email</span>
      <input v-model.trim="email" type="email" autocomplete="email" required>
      <p v-if="fieldErrors.email" class="field__error" role="alert">{{ fieldErrors.email }}</p>
    </label>

    <label class="field">
      <span>Пароль</span>
      <input
        v-model="password"
        type="password"
        autocomplete="new-password"
        required
        minlength="15"
        maxlength="128"
      >
      <p v-if="fieldErrors.password" class="field__error" role="alert">{{ fieldErrors.password }}</p>
      <p v-else class="form__hint">Не короче 15 символов.</p>
    </label>

    <p v-if="generalError" class="form__error" role="alert">
      {{ generalError }}
      <NuxtLink v-if="registeredNeedsLogin" :to="{ path: '/login', query: route.query }">
        Перейти на страницу входа
      </NuxtLink>
    </p>

    <button class="button" :disabled="pending">{{ pending ? 'Регистрируем…' : 'Зарегистрироваться' }}</button>

    <p class="form__hint">
      Уже есть аккаунт?
      <NuxtLink :to="{ path: '/login', query: route.query }">Войти</NuxtLink>
    </p>
  </form>
</template>