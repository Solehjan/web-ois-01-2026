import type { SeatsUpdate } from '~/types/api'

const HIDDEN_CLOSE_DELAY_MS = 60_000

export default defineNuxtPlugin(() => {
  const live = useLiveSeats()
  const statuses = useLiveStatuses()
  const connection = useLiveConnection()

  let source: EventSource | null = null
  let hideTimer: ReturnType<typeof setTimeout> | undefined

  function syncConnectionState() {
    connection.value = source && source.readyState === EventSource.OPEN ? 'open' : 'reconnecting'
  }

  function connect() {
    if (source && source.readyState !== EventSource.CLOSED) {
      return
    }
    connection.value = 'reconnecting'
    source = new EventSource('/api/live/seats')

    source.addEventListener('open', () => {
      syncConnectionState()
    })

    source.addEventListener('error', () => {
      syncConnectionState()
    })

    source.addEventListener('snapshot', (message) => {
      const items: SeatsUpdate[] = JSON.parse(message.data)
      live.value = Object.fromEntries(items.map(item => [item.event_id, item.free_seats]))
      const nextStatuses: Record<number, string> = {}
      for (const item of items) {
        if (item.status) nextStatuses[item.event_id] = item.status
      }
      statuses.value = nextStatuses
      syncConnectionState()
    })

    source.addEventListener('seats', (message) => {
      const { event_id, free_seats, status }: SeatsUpdate = JSON.parse(message.data)
      live.value[event_id] = free_seats
      if (status) {
        statuses.value[event_id] = status
      }
    })
  }

  function disconnect() {
    if (source) {
      source.close()
      source = null
    }
    connection.value = 'reconnecting'
  }

  onNuxtReady(() => {
    connect()

    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        clearTimeout(hideTimer)
        hideTimer = setTimeout(() => {
          disconnect()
        }, HIDDEN_CLOSE_DELAY_MS)
      }
      else {
        clearTimeout(hideTimer)
        if (!source || source.readyState === EventSource.CLOSED) {
          connect()
        }
        else {
          syncConnectionState()
        }
      }
    })

    window.addEventListener('pagehide', () => {
      clearTimeout(hideTimer)
      disconnect()
    })
  })
})