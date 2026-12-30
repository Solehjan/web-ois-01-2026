export default defineEventHandler(async (event) => {
  const body = await readBody<{ full_name?: string, email?: string, password?: string }>(event)

  const reg = await callApi(event, '/api/auth/register', {
    method: 'POST',
    body,
  })
  if (reg.status !== 201) {
    setResponseStatus(event, reg.status)
    return reg.data ?? null
  }

  try {
    const login = await callApi(event, '/api/auth/login', {
      method: 'POST',
      body: { email: body?.email, password: body?.password },
    })
    if (login.status >= 200 && login.status < 300) {
      setResponseStatus(event, 201)
      return login.data
    }
  }
  catch {
    // API недоступен между запросами — обработаем ниже
  }

  setResponseStatus(event, 503)
  return {
    registered: true,
    detail: 'Учётная запись создана, но автоматически войти не удалось. Пожалуйста, войдите с вашим паролем.',
  }
})