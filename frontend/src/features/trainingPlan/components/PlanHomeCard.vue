<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { ChevronRight } from '@lucide/vue'

import PlanMetricBar from '@/features/trainingPlan/components/PlanMetricBar.vue'
import { Card } from '@/components/ui/card'
import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'
import { useTrainingPlanProgress } from '@/features/trainingPlan/composables/useTrainingPlan'
import { countdown, currentWeek, percentOf } from '@/features/trainingPlan/utils/trainingPlan'

/**
 * Homelab fork: the plan on the home page while it runs: this week's total,
 * what is left of it, and the days to the race. Renders nothing without a
 * current week (no plan, or before or after it), or while loading or failing:
 * the Plan page shows those states.
 */
const { t } = useI18n()
const format = usePlanFormat()
const query = useTrainingPlanProgress()

const plan = computed(() => query.data.value ?? null)
const week = computed(() => (plan.value ? currentWeek(plan.value) : null))
const race = computed(() => {
  const p = plan.value
  if (!p) {
    return null
  }
  const left = countdown(p.today, p.race.date)
  return {
    label: t('trainingPlan.countdown.label', { race: p.race.name }),
    value:
      left.weeks > 0
        ? t('trainingPlan.countdown.value', { weeks: left.weeks, days: left.rest })
        : t('trainingPlan.countdown.days', left.days),
  }
})
const openSessions = computed(
  () => week.value?.sessions.filter((s) => !s.activity && !s.excludedFromTotals).length ?? 0,
)
</script>

<template>
  <Card v-if="plan && week" class="flex flex-col gap-3" data-testid="plan-home-card">
    <header class="flex items-baseline justify-between gap-2">
      <h2 class="text-card-heading">{{ t('trainingPlan.home.title') }}</h2>
      <span class="text-hint">
        {{ t('trainingPlan.weekOf', { week: week.number, total: plan.weeks.length }) }}
      </span>
    </header>

    <PlanMetricBar
      :label="t('trainingPlan.metrics.total')"
      :actual="format.time(week.actual.totalS)"
      :target="format.time(week.targets.totalS)"
      :percent="percentOf(week.actual.totalS, week.targets.totalS)"
    />

    <template v-if="week.remaining">
      <dl
        v-if="week.remaining.totalS > 0"
        class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-body"
      >
        <dt class="text-caption">{{ t('trainingPlan.thisWeek.left') }}</dt>
        <dd class="text-end font-medium tabular-nums">{{ format.time(week.remaining.totalS) }}</dd>
        <template v-if="week.remaining.longRunS > 0">
          <dt class="text-caption">{{ t('trainingPlan.thisWeek.longRun') }}</dt>
          <dd class="text-end tabular-nums">{{ format.time(week.remaining.longRunS) }}</dd>
        </template>
        <template v-if="openSessions > 0">
          <dt class="text-caption">{{ t('trainingPlan.thisWeek.sessions') }}</dt>
          <dd class="text-end tabular-nums">{{ openSessions }}</dd>
        </template>
        <dt class="text-caption">{{ t('trainingPlan.thisWeek.easy') }}</dt>
        <dd class="text-end tabular-nums" data-testid="plan-home-easy">
          {{ format.time(week.remaining.easyS) }}
        </dd>
      </dl>
      <p v-else class="text-body">{{ t('trainingPlan.thisWeek.reached') }}</p>
    </template>

    <p v-if="race" class="text-body">
      <span class="text-caption">{{ race.label }}</span
      >{{ ' ' }}<span class="font-medium">{{ race.value }}</span>
    </p>

    <RouterLink
      :to="{ name: 'training-plan' }"
      class="flex items-center gap-1 self-start text-body text-brand hover:underline"
    >
      {{ t('trainingPlan.home.open') }}
      <ChevronRight class="size-4" aria-hidden="true" />
    </RouterLink>
  </Card>
</template>
