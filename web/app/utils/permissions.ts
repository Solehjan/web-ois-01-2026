import type { User } from '~/types/api'

export function canManageClub(user: User | null | undefined, clubId: number): boolean {
  if (!user) return false
  if (user.role === 'admin') return true
  return user.role === 'organizer' && user.clubs.some(c => c.id === clubId)
}