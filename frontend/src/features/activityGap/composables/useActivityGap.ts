import { computed, type MaybeRefOrGetter, toValue } from 'vue'
import { storeToRefs } from 'pinia'
import { useQuery } from '@tanstack/vue-query'

import type { Activity } from '@/features/activities/types'

import { queryKeys } from '@/services/queryKeys'
import { useAuthStore } from '@/features/auth/stores/auth'
import { fetchActivityGap } from '@/features/activityGap/services/activityGap'
import { activityTypeIsRunning } from '@/features/activities/utils/activityType'

/**
 * Query key for one activity's GAP. Under the `activities` prefix so every
 * existing `queryKeys.activities.all()` invalidation (an edit that changes
 * the type, a delete) refreshes it.
 */
export function activityGapQueryKey(activityId: number, authenticated: boolean) {
  return [
    ...queryKeys.activities.all(),
    'homelab-activity-gap',
    { id: activityId, authenticated },
  ] as const
}

/**
 * The grade-adjusted pace of a run. Any other activity sends no request.
 *
 * @param activity - The activity shown.
 * @returns The TanStack query result, in seconds per metre.
 */
export function useActivityGap(activity: MaybeRefOrGetter<Activity>) {
  const { isAuthenticated } = storeToRefs(useAuthStore())
  const activityId = computed(() => toValue(activity).id)

  return useQuery({
    queryKey: computed(() => activityGapQueryKey(activityId.value, isAuthenticated.value)),
    queryFn: ({ signal }) =>
      fetchActivityGap(activityId.value, { authenticated: isAuthenticated.value, signal }),
    enabled: computed(() => activityTypeIsRunning(toValue(activity).activityType)),
  })
}
