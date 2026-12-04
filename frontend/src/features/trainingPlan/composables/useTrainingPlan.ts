import { useQuery } from '@tanstack/vue-query'

import { queryKeys } from '@/services/queryKeys'
import { fetchTrainingPlanProgress } from '@/features/trainingPlan/services/trainingPlan'
import { localTodayIso } from '@/features/trainingLog/utils/trainingLog'

/**
 * Activities synced by the server (Garmin) and tags set by other clients never
 * pass through this app's mutations, so an open page also polls.
 */
export const PLAN_REFETCH_MS = 5 * 60 * 1000

/**
 * Query keys for the plan. They live under the `activities` prefix so every
 * existing `queryKeys.activities.all()` invalidation (upload, edit, delete,
 * tag change) refreshes the plan's progress too; lap-intensity changes
 * invalidate `trainingPlanQueryKeys.all()` themselves.
 */
export const trainingPlanQueryKeys = {
  all: () => [...queryKeys.activities.all(), 'homelab-training-plan'] as const,
  progress: (today: string) => [...trainingPlanQueryKeys.all(), 'progress', today] as const,
}

/**
 * The signed-in user's current plan and its progress as of today. `null`
 * data means there is no plan. Refetched on mount, on focus and every few
 * minutes while shown, since progress is computed from the activities.
 *
 * @returns The TanStack query result.
 */
export function useTrainingPlanProgress() {
  const today = localTodayIso()
  return useQuery({
    queryKey: trainingPlanQueryKeys.progress(today),
    queryFn: ({ signal }) => fetchTrainingPlanProgress(today, signal),
    refetchInterval: PLAN_REFETCH_MS,
  })
}
