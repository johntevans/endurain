import type {
  Compliance,
  PlanRace,
  PlanWeek,
  TrainingPlanProgress,
} from '@/features/trainingPlan/types'

/** Within this share of the target a finished week is on target. */
export const ON_TARGET = 0.05
/** Within this share it is near; beyond, off (over as well as under). */
export const NEAR_TARGET = 0.1
/** Absorbs floating-point error, so exactly 5% off is still on target. */
const EPSILON = 1e-9

/** Bar and dot colour per compliance band. */
export const COMPLIANCE_BG: Record<Compliance, string> = {
  on: 'bg-brand',
  near: 'bg-warning',
  off: 'bg-destructive',
}

/**
 * How close an actual is to its target, either way. Going over counts like
 * falling short: the plan holds the total rather than pushing it.
 *
 * @returns The band, or `null` when there is no target.
 */
export function compliance(actual: number, target: number): Compliance | null {
  if (target <= 0) {
    return null
  }
  const off = Math.abs(actual / target - 1) - EPSILON
  if (off <= ON_TARGET) {
    return 'on'
  }
  return off <= NEAR_TARGET ? 'near' : 'off'
}

/** An actual as a percentage of its target, for a bar (0–100, capped). */
export function percentOf(actual: number, target: number): number {
  if (target <= 0) {
    return actual > 0 ? 100 : 0
  }
  return Math.min(100, Math.max(0, Math.round((actual / target) * 100)))
}

function dayNumber(iso: string): number {
  return (
    Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) /
    86_400_000
  )
}

/** Whole days from one `YYYY-MM-DD` to another (negative when `to` is earlier). */
export function daysBetween(from: string, to: string): number {
  return Math.round(dayNumber(to) - dayNumber(from))
}

/** Days until a date split into weeks and days. */
export function countdown(
  today: string,
  date: string,
): { days: number; weeks: number; rest: number } {
  const days = daysBetween(today, date)
  return { days, weeks: Math.floor(Math.max(days, 0) / 7), rest: Math.max(days, 0) % 7 }
}

/** The current week, if the plan is running. */
export function currentWeek(plan: TrainingPlanProgress): PlanWeek | null {
  return plan.weeks.find((week) => week.status === 'current') ?? null
}

/** The next `count` weeks after today's. */
export function upcomingWeeks(plan: TrainingPlanProgress, count: number): PlanWeek[] {
  return plan.weeks.filter((week) => week.status === 'future').slice(0, count)
}

/** Finished weeks, latest first. */
export function pastWeeks(plan: TrainingPlanProgress): PlanWeek[] {
  return plan.weeks.filter((week) => week.status === 'past').reverse()
}

/** Every race in the plan, goal race included, in date order. */
export function allRaces(plan: TrainingPlanProgress): PlanRace[] {
  return [...plan.races, plan.race].sort((a, b) => a.date.localeCompare(b.date))
}

/** Races from today on, goal race excluded. */
export function upcomingRaces(plan: TrainingPlanProgress): PlanRace[] {
  return plan.races
    .filter((race) => race.date >= plan.today)
    .sort((a, b) => a.date.localeCompare(b.date))
}

/** The races that fall in a week. */
export function racesInWeek(plan: TrainingPlanProgress, week: PlanWeek): PlanRace[] {
  return allRaces(plan).filter((race) => race.date >= week.start && race.date <= week.end)
}

/** Sessions done and planned in a week. */
export function sessionCount(week: PlanWeek): { done: number; planned: number } {
  return {
    done: week.sessions.filter((session) => session.activity !== null).length,
    planned: week.sessions.length,
  }
}
