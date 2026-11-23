/**
 * Homelab fork: a lap's time without the watch's pauses, and the pauses
 * themselves. A device's lap pace and averages are over lap (timer) time, so
 * the lap tables show and average by it. Pure, so it is unit-testable.
 */
import type { ActivityLap } from '@/features/activities/types'

/** Shortest gap between elapsed and lap time that counts as a pause, in seconds. */
const MIN_PAUSE_SECONDS = 1

/**
 * A lap's time with pauses left out, or its elapsed time when the file had no
 * timer time.
 *
 * @param lap - The lap.
 * @returns Seconds, or `null` when the lap has neither time.
 */
export function lapTime(lap: ActivityLap): number | null {
  return lap.totalTimerTime ?? lap.totalElapsedTime
}

/**
 * How long the watch was paused during a lap.
 *
 * @param lap - The lap.
 * @returns Seconds, or `null` when it was not paused.
 */
export function lapPause(lap: ActivityLap): number | null {
  if (lap.totalElapsedTime === null || lap.totalTimerTime === null) {
    return null
  }
  const pause = lap.totalElapsedTime - lap.totalTimerTime
  return pause >= MIN_PAUSE_SECONDS ? pause : null
}

/**
 * A lap's pause as the difference of its two times in whole seconds, so it
 * agrees with a table that shows both that way.
 *
 * @param lap - The lap.
 * @returns Whole seconds, or `null` when it was not paused.
 */
export function wholeSecondLapPause(lap: ActivityLap): number | null {
  return lapPause(lap) === null
    ? null
    : Math.floor(lap.totalElapsedTime!) - Math.floor(lap.totalTimerTime!)
}
