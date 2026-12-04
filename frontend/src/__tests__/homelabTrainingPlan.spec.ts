// Homelab fork: the training plan page, its home card and their refresh rules.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { TrainingPlanProgressDto } from '@/features/trainingPlan/types'

import { apiFetch, HttpError } from '@/services/http'
import { queryKeys } from '@/services/queryKeys'
import i18n from '@/i18n'
import PlanHomeCard from '@/features/trainingPlan/components/PlanHomeCard.vue'
import TrainingPlanView from '@/features/trainingPlan/views/TrainingPlanView.vue'
import {
  PLAN_REFETCH_MS,
  trainingPlanQueryKeys,
} from '@/features/trainingPlan/composables/useTrainingPlan'
import {
  fetchTrainingPlanProgress,
  mapTrainingPlanProgress,
} from '@/features/trainingPlan/services/trainingPlan'
import {
  allRaces,
  compliance,
  countdown,
  currentWeek,
  daysBetween,
  pastWeeks,
  percentOf,
  racesInWeek,
  sessionCount,
  upcomingRaces,
  upcomingWeeks,
} from '@/features/trainingPlan/utils/trainingPlan'

const viewer = vi.hoisted(() => ({ value: { id: 1, units: 'imperial' } as unknown }))
vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: viewer }),
}))
vi.mock('@/services/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/http')>()),
  apiFetch: vi.fn<typeof apiFetch>(),
}))

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
})

const H = 3600
const M = 60

function activity(id: number, date: string, timer: number, quality = 0) {
  return { id, name: `Run ${id}`, local_date: date, timer_s: timer, quality_s: quality }
}

function weekDto(
  number: number,
  start: string,
  end: string,
  status: 'past' | 'current' | 'future',
) {
  return {
    number,
    start_date: start,
    end_date: end,
    status,
    phase: 'Base',
    focus: `Focus ${number}`,
    strides: '4 x 15 s',
    notes: null,
    targets: {
      total_s: 7 * H,
      quality_s: H,
      easy_s: 3 * H,
      long_run_s: 2 * H,
      elevation_m: 300,
      strength: 2,
      prehab: 2,
    },
    sessions: [
      {
        kind: 'short',
        label: '10 x 3 min',
        duration_s: H,
        quality_s: 30 * M,
        excluded_from_totals: false,
        activity: null,
      },
      {
        kind: 'long',
        label: '3 x 10 min',
        duration_s: H,
        quality_s: 30 * M,
        excluded_from_totals: false,
        activity: null,
      },
    ],
    extra_sessions: [],
    actual: {
      total_s: 0,
      quality_s: 0,
      easy_s: 0,
      long_run: null,
      distance_m: 0,
      elevation_m: 0,
      runs: 0,
      strength: 0,
      prehab: 0,
    },
    remaining: null,
  }
}

function progressDto(): TrainingPlanProgressDto {
  const past = weekDto(1, '2026-11-23', '2026-11-29', 'past')
  past.actual = {
    total_s: 7 * H + 20 * M, // 4.8% over: on target
    quality_s: 50 * M, // 17% under: off
    easy_s: 3 * H,
    long_run: activity(5, '2026-11-29', 2 * H + 10 * M) as never, // 8% over: near
    distance_m: 77_250,
    elevation_m: 280,
    runs: 6,
    strength: 2,
    prehab: 1,
  }
  past.sessions[0]!.activity = activity(1, '2026-11-23', H, 30 * M) as never
  past.sessions[1]!.activity = activity(2, '2026-11-25', H, 20 * M) as never

  const current = weekDto(2, '2026-11-30', '2026-12-06', 'current')
  current.sessions[0]!.activity = activity(11, '2026-11-30', H, 30 * M) as never
  current.actual = {
    ...current.actual,
    total_s: 4 * H,
    quality_s: 30 * M,
    easy_s: 3 * H,
    runs: 4,
    strength: 1,
  }
  // 3h left: the 1h long session and the 2h long run leave no easy running.
  current.remaining = {
    total_s: 3 * H,
    easy_s: 0,
    long_run_s: 2 * H,
    sessions: 1,
    days_left: 3,
  } as never

  return {
    slug: 'test-2027',
    name: 'Test Marathon 2027',
    goal: 'Under 3:30',
    source_revision: 'abc1234',
    uploaded_at: '2026-12-01T17:00:00Z',
    today: '2026-12-04',
    start_date: '2026-11-23',
    end_date: '2026-12-13',
    race: {
      name: 'Test Marathon',
      date: '2026-12-13',
      start_time: '7:00 am',
      role: 'A',
      goal: null,
    },
    races: [
      { name: 'Turkey 5K', date: '2026-11-26', start_time: null, role: 'B', goal: null },
      { name: 'Tune-up 10K', date: '2026-12-08', start_time: null, role: 'B', goal: null },
    ],
    current_week: 2,
    weeks: [past, current, weekDto(3, '2026-12-07', '2026-12-13', 'future')],
  } as TrainingPlanProgressDto
}

describe('training plan helpers (homelab fork)', () => {
  it('scores an actual against its target either way, 5% and 10% bands', () => {
    expect(compliance(105, 100)).toBe('on')
    expect(compliance(95, 100)).toBe('on')
    expect(compliance(110, 100)).toBe('near')
    expect(compliance(90, 100)).toBe('near')
    expect(compliance(111, 100)).toBe('off')
    expect(compliance(0, 100)).toBe('off')
    expect(compliance(30, 0)).toBeNull()
  })

  it('caps a bar at 0–100%', () => {
    expect(percentOf(30, 60)).toBe(50)
    expect(percentOf(90, 60)).toBe(100)
    expect(percentOf(0, 0)).toBe(0)
    expect(percentOf(10, 0)).toBe(100)
  })

  it('counts days and weeks to a race', () => {
    expect(daysBetween('2026-12-04', '2027-03-07')).toBe(93)
    expect(countdown('2026-12-04', '2027-03-07')).toEqual({ days: 93, weeks: 13, rest: 2 })
    expect(countdown('2027-03-07', '2027-03-07')).toEqual({ days: 0, weeks: 0, rest: 0 })
    expect(countdown('2027-03-08', '2027-03-07').days).toBe(-1)
  })

  it('splits the weeks and finds the races', () => {
    const plan = mapTrainingPlanProgress(progressDto())
    expect(currentWeek(plan)?.number).toBe(2)
    expect(upcomingWeeks(plan, 4).map((w) => w.number)).toEqual([3])
    expect(pastWeeks(plan).map((w) => w.number)).toEqual([1])
    expect(allRaces(plan).map((r) => r.name)).toEqual(['Turkey 5K', 'Tune-up 10K', 'Test Marathon'])
    expect(upcomingRaces(plan).map((r) => r.name)).toEqual(['Tune-up 10K'])
    expect(racesInWeek(plan, plan.weeks[2]!).map((r) => r.name)).toEqual([
      'Tune-up 10K',
      'Test Marathon',
    ])
    expect(sessionCount(plan.weeks[1]!)).toEqual({ done: 1, planned: 2 })
  })
})

describe('training plan service (homelab fork)', () => {
  it("asks for today's progress and maps it", async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(progressDto())
    const plan = await fetchTrainingPlanProgress('2026-12-04')
    expect(vi.mocked(apiFetch).mock.calls[0]?.[0]).toBe(
      '/homelab/training_plans/progress?today=2026-12-04',
    )
    expect(plan?.weeks[1]?.remaining).toEqual({
      totalS: 3 * H,
      easyS: 0,
      longRunS: 2 * H,
      sessions: 1,
      daysLeft: 3,
    })
    expect(plan?.weeks[0]?.actual.longRun?.date).toBe('2026-11-29')
  })

  it('reads "no plan" as null, and rethrows anything else', async () => {
    vi.mocked(apiFetch).mockRejectedValueOnce(
      new HttpError(404, 'Not Found', 'Training plan not found', 'urn:endurain:error:not-found'),
    )
    await expect(fetchTrainingPlanProgress('2026-12-04')).resolves.toBeNull()

    const failure = new HttpError(500, 'Internal Server Error', null, 'urn:endurain:error:internal')
    vi.mocked(apiFetch).mockRejectedValueOnce(failure)
    await expect(fetchTrainingPlanProgress('2026-12-04')).rejects.toBe(failure)
  })
})

describe('training plan refresh (homelab fork)', () => {
  it('lives under the activities key, so every activity change refetches it', () => {
    const activities = queryKeys.activities.all()
    expect(trainingPlanQueryKeys.progress('2026-12-04').slice(0, activities.length)).toEqual([
      ...activities,
    ])
  })

  it('is refetched when an activity mutation invalidates the activities domain', async () => {
    vi.mocked(apiFetch).mockResolvedValue(progressDto())
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    await client.fetchQuery({
      queryKey: trainingPlanQueryKeys.progress('2026-12-04'),
      queryFn: () => fetchTrainingPlanProgress('2026-12-04'),
    })
    expect(apiFetch).toHaveBeenCalledTimes(1)

    // What useSetActivityTagsMutation and every activity edit do on settle.
    await client.invalidateQueries({ queryKey: queryKeys.activities.all() })
    expect(client.getQueryState(trainingPlanQueryKeys.progress('2026-12-04'))?.isInvalidated).toBe(
      true,
    )
  })

  it('polls while shown, for activities synced by the server', () => {
    expect(PLAN_REFETCH_MS).toBe(300_000)
  })
})

function plugins() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'home', component: PlanHomeCard },
      { path: '/plan', name: 'training-plan', component: TrainingPlanView },
      { path: '/activity/:id', name: 'activity', component: PlanHomeCard },
    ],
  })
  return [
    i18n,
    router,
    [
      VueQueryPlugin,
      { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
    ],
  ] as never
}

describe('TrainingPlanView (homelab fork)', () => {
  it('shows the countdown, this week, what is left, the weeks ahead and past weeks', async () => {
    vi.mocked(apiFetch).mockResolvedValue(progressDto())
    const wrapper = mount(TrainingPlanView, { global: { plugins: plugins() } })
    await flushPromises()

    expect(wrapper.get('h1').text()).toBe('Test Marathon 2027')
    const countdownCard = wrapper.get('[data-testid="plan-countdown"]').text()
    expect(countdownCard).toContain('Week 2 of 3')
    expect(countdownCard).toContain('Test Marathon in')
    expect(countdownCard).toContain('1w 2d')
    expect(countdownCard).toContain('Tune-up 10K in')
    expect(countdownCard).toContain('4 days')
    expect(countdownCard).not.toContain('Turkey 5K')

    const remaining = wrapper.get('[data-testid="plan-remaining"]').text()
    expect(wrapper.get('[data-testid="plan-remaining-total"]').text()).toBe('3h 0m to go')
    expect(remaining).toContain('Long run')
    expect(remaining).toContain('2h 0m')
    expect(remaining).toContain('3 x 10 min')
    expect(wrapper.get('[data-testid="plan-remaining-easy"]').text()).toBe('0m')
    expect(remaining).toContain('3 days left, today included')

    const thisWeek = wrapper.get('[data-testid="plan-current-week"]').text()
    expect(thisWeek).toContain('4h 0m of 7h 0m')
    expect(thisWeek).toContain('Not yet: a run counts as the long run')

    const cards = wrapper.findAll('[data-testid="plan-week-card"]')
    expect(cards).toHaveLength(1)
    expect(cards[0]!.text()).toContain('Week 3')
    expect(cards[0]!.text()).toContain('Tune-up 10K')

    const past = wrapper.get('[data-testid="plan-past-weeks"]')
    expect(past.findAll('tbody tr')).toHaveLength(1)
    const row = past.get('tbody tr').text()
    expect(row).toContain('7h 20m')
    expect(row).toContain('2 / 2')
    expect(row).toContain('48.0 mi')
    const bands = past.findAll('tbody [role="img"]').map((dot) => dot.attributes('aria-label'))
    expect(bands).toEqual(['On target', 'More than 10% off', 'Within 10%'])
  })

  it('links done sessions to their activities', async () => {
    vi.mocked(apiFetch).mockResolvedValue(progressDto())
    const wrapper = mount(TrainingPlanView, { global: { plugins: plugins() } })
    await flushPromises()
    const links = wrapper
      .get('[data-testid="plan-current-week"] [data-testid="plan-sessions"]')
      .findAll('a')
    expect(links.map((a) => a.attributes('href'))).toEqual(['/activity/11'])
  })

  it('explains how to get a plan when there is none', async () => {
    vi.mocked(apiFetch).mockRejectedValue(
      new HttpError(404, 'Not Found', null, 'urn:endurain:error:not-found'),
    )
    const wrapper = mount(TrainingPlanView, { global: { plugins: plugins() } })
    await flushPromises()
    expect(wrapper.text()).toContain('No training plan')
  })
})

describe('PlanHomeCard (homelab fork)', () => {
  it("shows this week's total, what is left and the days to the race", async () => {
    vi.mocked(apiFetch).mockResolvedValue(progressDto())
    const wrapper = mount(PlanHomeCard, { global: { plugins: plugins() } })
    await flushPromises()
    const card = wrapper.get('[data-testid="plan-home-card"]').text()
    expect(card).toContain('Week 2 of 3')
    expect(card).toContain('4h 0m of 7h 0m')
    expect(card).toContain('3h 0m')
    expect(card).toContain('Test Marathon in 1w 2d')
    expect(wrapper.get('[data-testid="plan-home-easy"]').text()).toBe('0m')
  })

  it('renders nothing without a plan or outside it', async () => {
    vi.mocked(apiFetch).mockRejectedValue(
      new HttpError(404, 'Not Found', null, 'urn:endurain:error:not-found'),
    )
    const none = mount(PlanHomeCard, { global: { plugins: plugins() } })
    await flushPromises()
    expect(none.find('[data-testid="plan-home-card"]').exists()).toBe(false)

    const finished = progressDto()
    finished.current_week = null
    finished.weeks = finished.weeks.map((week) => ({ ...week, status: 'past', remaining: null }))
    vi.mocked(apiFetch).mockResolvedValue(finished)
    const after = mount(PlanHomeCard, { global: { plugins: plugins() } })
    await flushPromises()
    expect(after.find('[data-testid="plan-home-card"]').exists()).toBe(false)
  })
})
