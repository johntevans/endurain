import { apiFetch } from '@/services/http'

import type { ActivityGapReadDto } from '@/features/activityGap/types'

/**
 * Fetches a run's grade-adjusted pace. Unauthenticated viewers use the public
 * endpoint, which only answers for publicly shareable activities.
 *
 * @param activityId - Activity identifier.
 * @param context - Whether the viewer is authenticated, and an optional abort signal.
 * @returns The pace in seconds per metre, or `null` when the activity has none.
 * @throws {HttpError} When the request fails.
 */
export async function fetchActivityGap(
  activityId: number,
  context: { authenticated: boolean; signal?: AbortSignal },
): Promise<number | null> {
  const base = context.authenticated ? '/homelab/activity_gap' : '/public/homelab/activity_gap'
  const params = new URLSearchParams({ activity_id: String(activityId) })
  const dto = await apiFetch<ActivityGapReadDto>(`${base}?${params.toString()}`, {
    auth: context.authenticated,
    signal: context.signal,
  })
  return dto.gap_pace ?? null
}
