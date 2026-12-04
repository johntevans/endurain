import { apiFetch, HttpError } from '@/services/http'

import type {
  PlanActivity,
  PlanActivityDto,
  PlanRace,
  PlanRaceDto,
  PlanWeek,
  PlanWeekProgressDto,
  TrainingPlanProgress,
  TrainingPlanProgressDto,
} from '@/features/trainingPlan/types'

const NOT_FOUND = 'urn:endurain:error:not-found'

function mapActivity(dto: PlanActivityDto): PlanActivity {
  return {
    id: dto.id,
    name: dto.name,
    date: dto.local_date,
    timerS: dto.timer_s,
    qualityS: dto.quality_s ?? 0,
  }
}

function mapRace(dto: PlanRaceDto): PlanRace {
  return {
    name: dto.name,
    date: dto.date,
    startTime: dto.start_time ?? null,
    role: dto.role ?? null,
    goal: dto.goal ?? null,
  }
}

function mapWeek(dto: PlanWeekProgressDto): PlanWeek {
  const t = dto.targets
  const a = dto.actual
  return {
    number: dto.number,
    start: dto.start_date,
    end: dto.end_date,
    status: dto.status,
    phase: dto.phase ?? null,
    focus: dto.focus ?? null,
    strides: dto.strides ?? null,
    notes: dto.notes ?? null,
    targets: {
      totalS: t.total_s,
      qualityS: t.quality_s ?? 0,
      easyS: t.easy_s ?? 0,
      longRunS: t.long_run_s ?? 0,
      elevationM: t.elevation_m ?? null,
      strength: t.strength ?? 0,
      prehab: t.prehab ?? 0,
    },
    sessions: dto.sessions.map((s) => ({
      kind: s.kind,
      label: s.label,
      durationS: s.duration_s,
      qualityS: s.quality_s ?? 0,
      excludedFromTotals: s.excluded_from_totals ?? false,
      activity: s.activity ? mapActivity(s.activity) : null,
    })),
    extraSessions: (dto.extra_sessions ?? []).map(mapActivity),
    actual: {
      totalS: a.total_s,
      qualityS: a.quality_s,
      easyS: a.easy_s,
      longRun: a.long_run ? mapActivity(a.long_run) : null,
      distanceM: a.distance_m,
      elevationM: a.elevation_m,
      runs: a.runs,
      strength: a.strength,
      prehab: a.prehab,
    },
    remaining: dto.remaining
      ? {
          totalS: dto.remaining.total_s ?? 0,
          easyS: dto.remaining.easy_s ?? 0,
          longRunS: dto.remaining.long_run_s ?? 0,
          sessions: dto.remaining.sessions ?? 0,
          daysLeft: dto.remaining.days_left,
        }
      : null,
  }
}

/** Maps the progress DTO to the view model. */
export function mapTrainingPlanProgress(dto: TrainingPlanProgressDto): TrainingPlanProgress {
  return {
    slug: dto.slug,
    name: dto.name,
    goal: dto.goal ?? null,
    sourceRevision: dto.source_revision ?? null,
    uploadedAt: dto.uploaded_at,
    today: dto.today,
    start: dto.start_date,
    end: dto.end_date,
    race: mapRace(dto.race),
    races: dto.races.map(mapRace),
    currentWeek: dto.current_week ?? null,
    weeks: dto.weeks.map(mapWeek),
  }
}

/**
 * Fetches the signed-in user's current plan with every week's progress.
 *
 * @param today - The user's local date, `YYYY-MM-DD`.
 * @param signal - Optional abort signal.
 * @returns The plan, or `null` when the user has none.
 * @throws {HttpError} When the request fails for any other reason.
 */
export async function fetchTrainingPlanProgress(
  today: string,
  signal?: AbortSignal,
): Promise<TrainingPlanProgress | null> {
  const params = new URLSearchParams({ today })
  try {
    const dto = await apiFetch<TrainingPlanProgressDto>(
      `/homelab/training_plans/progress?${params.toString()}`,
      { signal },
    )
    return mapTrainingPlanProgress(dto)
  } catch (error) {
    if (error instanceof HttpError && error.type === NOT_FOUND) {
      return null
    }
    throw error
  }
}
