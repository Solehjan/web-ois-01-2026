import type { MaybeRefOrGetter } from 'vue'
import type { EventItem } from '~/types/api'

export type LiveConnectionState = 'open' | 'reconnecting'

export const useLiveSeats = () => useState<Record<number, number>>('live-seats', () => ({}))
export const useLiveStatuses = () => useState<Record<number, string>>('live-statuses', () => ({}))
export const useLiveConnection = () =>
  useState<LiveConnectionState>('live-connection', () => 'reconnecting')

export function useFreeSeats(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'free_seats'>>) {
  const live = useLiveSeats()
  return computed(() => {
    const { id, free_seats } = toValue(event)
    return live.value[id] ?? free_seats
  })
}

export function useEventStatus(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'status'>>) {
  const liveStatuses = useLiveStatuses()
  return computed(() => {
    const { id, status } = toValue(event)
    return liveStatuses.value[id] ?? status
  })
}