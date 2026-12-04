<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ClipboardList } from '@lucide/vue'

import type { ChartRenderOptions } from '@/composables/useChartProvider'
import type { PlanRace } from '@/features/trainingPlan/types'

import FitnessChartCard from '@/features/trainingLoad/components/FitnessChartCard.vue'
import PlanCurrentWeek from '@/features/trainingPlan/components/PlanCurrentWeek.vue'
import PlanPastWeeks from '@/features/trainingPlan/components/PlanPastWeeks.vue'
import PlanWeekCard from '@/features/trainingPlan/components/PlanWeekCard.vue'
import { Card } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { ErrorState } from '@/components/ui/error-state'
import { Skeleton } from '@/components/ui/skeleton'
import { themeColor } from '@/lib/themeColor'
import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'
import { useTrainingPlanProgress } from '@/features/trainingPlan/composables/useTrainingPlan'
import {
  countdown,
  currentWeek,
  pastWeeks,
  racesInWeek,
  upcomingRaces,
  upcomingWeeks,
} from '@/features/trainingPlan/utils/trainingPlan'

/**
 * Homelab fork: the training plan page. Where the plan stands (week and race
 * countdown), this week's targets and what is left of them, the whole build
 * against what was run, the weeks ahead and the finished weeks scored.
 * Progress comes from the activities on every load, so it follows uploads
 * and edits without anything being re-sent.
 */
const UPCOMING_WEEKS = 4

const { t, locale } = useI18n()
const format = usePlanFormat()
const query = useTrainingPlanProgress()
const plan = computed(() => query.data.value ?? null)

const thisWeek = computed(() => (plan.value ? currentWeek(plan.value) : null))
const ahead = computed(() => (plan.value ? upcomingWeeks(plan.value, UPCOMING_WEEKS) : []))
const past = computed(() => (plan.value ? pastWeeks(plan.value) : []))

const weekLabel = computed(() => {
  const p = plan.value
  if (!p) {
    return ''
  }
  if (p.currentWeek !== null) {
    return t('trainingPlan.weekOf', { week: p.currentWeek, total: p.weeks.length })
  }
  return p.today < p.start
    ? t('trainingPlan.startsOn', { date: format.day(p.start) })
    : t('trainingPlan.finished')
})

/** The goal race first, then the races on the way still to come. */
const countdowns = computed(() => {
  const p = plan.value
  if (!p) {
    return []
  }
  return [p.race, ...upcomingRaces(p)].map((race: PlanRace) => {
    const left = countdown(p.today, race.date)
    let value: string
    if (left.days > 0) {
      value =
        left.weeks > 0
          ? t('trainingPlan.countdown.value', { weeks: left.weeks, days: left.rest })
          : t('trainingPlan.countdown.days', left.days)
    } else if (left.days === 0) {
      value = t('trainingPlan.countdown.today', { race: race.name })
    } else {
      value = t('trainingPlan.countdown.past', { race: race.name, date: format.day(race.date) })
    }
    return {
      key: race.date + race.name,
      label: left.days > 0 ? t('trainingPlan.countdown.label', { race: race.name }) : race.name,
      value,
      date: format.day(race.date),
    }
  })
})

const RUN_COLOR = themeColor('--color-brand')
const TARGET_COLOR = themeColor('--color-goal')

const blockChart = computed<ChartRenderOptions>(() => {
  const weeks = plan.value?.weeks ?? []
  return {
    kind: 'bar',
    labels: weeks.map((week) => t('trainingPlan.weekNumber', { n: week.number })),
    hoverIndex: true,
    valueFormat: format.time,
    series: [
      {
        label: t('trainingPlan.block.actual'),
        // Weeks ahead have nothing yet; 0 draws no bar.
        data: weeks.map((week) => (week.status === 'future' ? 0 : week.actual.totalS)),
        color: RUN_COLOR,
      },
      {
        label: t('trainingPlan.block.target'),
        data: weeks.map((week) => week.targets.totalS),
        color: TARGET_COLOR,
        dashed: true,
      },
    ],
  }
})

const uploaded = computed(() => {
  const p = plan.value
  if (!p) {
    return ''
  }
  const date = new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium' }).format(
    new Date(p.uploadedAt),
  )
  return t('trainingPlan.uploaded', { date, revision: p.sourceRevision ?? '–' })
})
</script>

<template>
  <section class="flex flex-col gap-4">
    <div v-if="query.isPending.value" class="flex flex-col gap-3">
      <Skeleton class="h-20 w-full" />
      <Skeleton v-for="index in 2" :key="index" class="h-64 w-full" />
    </div>
    <ErrorState
      v-else-if="query.isError.value"
      :title="t('trainingPlan.error.title')"
      :description="t('trainingPlan.error.description')"
      @retry="query.refetch()"
    />
    <EmptyState
      v-else-if="!plan"
      :title="t('trainingPlan.empty.title')"
      :description="t('trainingPlan.empty.description')"
    >
      <template #icon>
        <ClipboardList class="size-8" aria-hidden="true" />
      </template>
    </EmptyState>

    <template v-else>
      <header class="flex flex-col gap-1">
        <h1 class="text-page-title">{{ plan.name }}</h1>
        <p v-if="plan.goal" class="text-hint">{{ plan.goal }}</p>
      </header>

      <Card class="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="plan-countdown">
        <div class="flex flex-col gap-1">
          <p class="text-caption">{{ t('trainingPlan.title') }}</p>
          <p class="text-metric font-medium leading-tight" data-testid="plan-week">
            {{ weekLabel }}
          </p>
        </div>
        <div v-for="item in countdowns" :key="item.key" class="flex flex-col gap-1">
          <p class="text-caption">{{ item.label }}</p>
          <p class="text-metric font-medium leading-tight">{{ item.value }}</p>
          <p class="text-hint">{{ item.date }}</p>
        </div>
      </Card>

      <PlanCurrentWeek v-if="thisWeek" :week="thisWeek" />

      <FitnessChartCard
        :title="t('trainingPlan.block.title')"
        :accent-color="RUN_COLOR"
        :render="blockChart"
      >
        <p class="text-hint">{{ t('trainingPlan.block.hint') }}</p>
      </FitnessChartCard>

      <section class="flex flex-col gap-3">
        <h2 class="text-section-heading">{{ t('trainingPlan.upcoming.title') }}</h2>
        <p v-if="ahead.length === 0" class="text-hint">{{ t('trainingPlan.upcoming.none') }}</p>
        <div v-else class="grid grid-cols-1 gap-3 md:grid-cols-2">
          <PlanWeekCard
            v-for="week in ahead"
            :key="week.number"
            :week="week"
            :races="racesInWeek(plan, week)"
          />
        </div>
      </section>

      <PlanPastWeeks :weeks="past" />

      <p class="text-hint">{{ uploaded }}</p>
    </template>
  </section>
</template>
