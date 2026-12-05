/**
 * Homelab fork: training plans. The owner uploads a plan of weekly targets
 * from their planning workspace; the backend (`backend/app/homelab/training_plan`)
 * computes each week's progress from the activities on every request.
 * Times are seconds, distances and elevation metres.
 */
import type { Schemas } from '@/types'

/** What a planned session is: a sub-threshold session, a race, or another workout. */
export type SessionKind = Schemas['SessionKind']

/** Where a plan week sits relative to today. */
export type WeekStatus = Schemas['WeekStatus']

/** A plan with its weeks' progress, as the endpoint returns it. */
export type TrainingPlanProgressDto = Schemas['TrainingPlanProgress']
export type PlanWeekProgressDto = Schemas['PlanWeekProgress']
export type PlanActivityDto = Schemas['PlanActivity']
export type PlanRaceDto = Schemas['PlanRace']

/** An activity counted in a week. */
export interface PlanActivity {
  id: number
  name: string
  /** Local date, `YYYY-MM-DD`. */
  date: string
  timerS: number
  qualityS: number
}

/** A race in the plan. */
export interface PlanRace {
  name: string
  /** `YYYY-MM-DD`. */
  date: string
  startTime: string | null
  role: string | null
  goal: string | null
}

/**
 * A week's targets. `longRunS` is 0 in a week without a long run. `easyS` is the
 * total less quality and the long run (sessions' warm-ups, rest and cool-downs
 * included), so quality, easy and the long run add up to the total.
 */
export interface PlanTargets {
  totalS: number
  qualityS: number
  easyS: number
  longRunS: number
  elevationM: number | null
  strength: number
  prehab: number
}

/** A planned session and the activity that did it. */
export interface PlanSession {
  kind: SessionKind
  label: string
  durationS: number
  qualityS: number
  excludedFromTotals: boolean
  activity: PlanActivity | null
}

/** What was run in a week. `easyS` is measured like the target's. */
export interface WeekActuals {
  totalS: number
  qualityS: number
  easyS: number
  longRun: PlanActivity | null
  distanceM: number
  elevationM: number
  runs: number
  strength: number
  prehab: number
}

/** What is left of the current week. `easyS` is the easy runs left after the whole sessions and long run left. */
export interface WeekRemaining {
  totalS: number
  easyS: number
  longRunS: number
  sessions: number
  /** Days left in the week, today included. */
  daysLeft: number
}

/** One plan week. */
export interface PlanWeek {
  number: number
  /** Monday and Sunday, `YYYY-MM-DD`. */
  start: string
  end: string
  status: WeekStatus
  phase: string | null
  focus: string | null
  strides: string | null
  notes: string | null
  targets: PlanTargets
  sessions: PlanSession[]
  extraSessions: PlanActivity[]
  actual: WeekActuals
  remaining: WeekRemaining | null
}

/** A plan and its progress as of `today`. */
export interface TrainingPlanProgress {
  slug: string
  name: string
  goal: string | null
  sourceRevision: string | null
  uploadedAt: string
  today: string
  start: string
  end: string
  race: PlanRace
  races: PlanRace[]
  /** Null before the plan starts or after it ends. */
  currentWeek: number | null
  weeks: PlanWeek[]
}

/** How close an actual is to its target. */
export type Compliance = 'on' | 'near' | 'off'
