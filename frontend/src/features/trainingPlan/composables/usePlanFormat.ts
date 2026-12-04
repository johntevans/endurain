import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Units } from '@/features/activities/utils/format'
import type { PlanWeek } from '@/features/trainingPlan/types'

import { useCurrentUser } from '@/features/auth/composables/useCurrentUser'
import {
  formatLogDuration,
  formatMetricValue,
  joinValue,
  weekOf,
  weekRangeLabel,
} from '@/features/trainingLog/utils/trainingLog'

/**
 * Formatters for the plan, in the signed-in user's units and locale: times
 * as the training log writes them (`7h 21m`), distance and elevation in km/m
 * or mi/ft.
 */
export function usePlanFormat() {
  const { locale } = useI18n()
  const { data: currentUser } = useCurrentUser()
  const units = computed<Units>(() => currentUser.value?.units ?? 'metric')

  const dayFormat = computed(
    () =>
      new Intl.DateTimeFormat(locale.value, {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        timeZone: 'UTC',
      }),
  )

  return {
    time: formatLogDuration,
    distance: (metres: number) => joinValue(formatMetricValue(metres, 'distance', units.value)),
    elevation: (metres: number) => joinValue(formatMetricValue(metres, 'elevation', units.value)),
    /** "Nov 30 – Dec 6": plan weeks run Monday to Sunday. */
    weekDates: (week: PlanWeek) => weekRangeLabel(weekOf(week.start, 'monday'), locale.value),
    /** "Sun, Mar 7". */
    day: (iso: string) => dayFormat.value.format(new Date(`${iso}T00:00:00Z`)),
  }
}
