<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PlanWeek } from '@/features/trainingPlan/types'

import PlanMetricBar from '@/features/trainingPlan/components/PlanMetricBar.vue'
import PlanSessionList from '@/features/trainingPlan/components/PlanSessionList.vue'
import { Card } from '@/components/ui/card'
import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'
import { percentOf } from '@/features/trainingPlan/utils/trainingPlan'

/**
 * Homelab fork: the current plan week. What is left first (the long run,
 * easy running and sessions still to do, without assuming which days are
 * run), then each target's progress and the sessions.
 */
const props = defineProps<{ week: PlanWeek }>()

const { t } = useI18n()
const format = usePlanFormat()

const targets = computed(() => props.week.targets)
const actual = computed(() => props.week.actual)
const remaining = computed(() => props.week.remaining)
const openSessions = computed(() =>
  props.week.sessions.filter((session) => !session.activity && !session.excludedFromTotals),
)
const openSessionsS = computed(() => openSessions.value.reduce((sum, s) => sum + s.durationS, 0))
const longRunS = computed(() => actual.value.longRun?.timerS ?? 0)
</script>

<template>
  <Card class="flex flex-col gap-4" data-testid="plan-current-week">
    <header class="flex flex-col gap-1">
      <h2 class="text-card-heading">
        {{ t('trainingPlan.thisWeek.title') }} ·
        {{ t('trainingPlan.weekNumber', { n: week.number }) }}
      </h2>
      <p class="text-hint">
        {{ format.weekDates(week) }}<template v-if="week.phase"> · {{ week.phase }}</template
        ><template v-if="week.focus"> · {{ week.focus }}</template>
      </p>
    </header>

    <section
      v-if="remaining"
      class="flex flex-col gap-2 rounded-lg bg-muted p-3"
      data-testid="plan-remaining"
    >
      <h3 class="text-caption">{{ t('trainingPlan.thisWeek.left') }}</h3>
      <p v-if="remaining.totalS <= 0" class="text-item-title">
        {{ t('trainingPlan.thisWeek.reached') }}
      </p>
      <template v-else>
        <p class="text-metric font-medium leading-tight" data-testid="plan-remaining-total">
          {{ t('trainingPlan.thisWeek.leftTotal', { time: format.time(remaining.totalS) }) }}
        </p>
        <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body">
          <template v-if="remaining.longRunS > 0">
            <dt class="text-caption">{{ t('trainingPlan.thisWeek.longRun') }}</dt>
            <dd class="tabular-nums">{{ format.time(remaining.longRunS) }}</dd>
          </template>
          <template v-if="openSessions.length > 0">
            <dt class="text-caption">{{ t('trainingPlan.thisWeek.sessions') }}</dt>
            <dd class="tabular-nums">
              {{ format.time(openSessionsS) }} ·
              {{ openSessions.map((s) => s.label).join('; ') }}
            </dd>
          </template>
          <dt class="text-caption">{{ t('trainingPlan.thisWeek.easy') }}</dt>
          <dd class="tabular-nums" data-testid="plan-remaining-easy">
            {{ format.time(remaining.easyS) }}
          </dd>
        </dl>
      </template>
      <p class="text-hint">
        {{ t('trainingPlan.thisWeek.daysLeft', remaining.daysLeft) }}
      </p>
    </section>

    <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <PlanMetricBar
        :label="t('trainingPlan.metrics.total')"
        :actual="format.time(actual.totalS)"
        :target="format.time(targets.totalS)"
        :percent="percentOf(actual.totalS, targets.totalS)"
      />
      <PlanMetricBar
        :label="t('trainingPlan.metrics.quality')"
        :actual="format.time(actual.qualityS)"
        :target="format.time(targets.qualityS)"
        :percent="percentOf(actual.qualityS, targets.qualityS)"
      />
      <div v-if="targets.longRunS > 0" class="flex flex-col gap-1">
        <PlanMetricBar
          :label="t('trainingPlan.metrics.longRun')"
          :actual="format.time(longRunS)"
          :target="format.time(targets.longRunS)"
          :percent="percentOf(longRunS, targets.longRunS)"
        />
        <p v-if="!actual.longRun" class="text-hint">
          {{ t('trainingPlan.thisWeek.longRunPending') }}
        </p>
      </div>
      <p v-else class="text-hint">{{ t('trainingPlan.thisWeek.noLongRun') }}</p>
      <PlanMetricBar
        :label="t('trainingPlan.metrics.easy')"
        :actual="format.time(actual.easyS)"
        :target="format.time(targets.easyS)"
        :percent="percentOf(actual.easyS, targets.easyS)"
      />
      <PlanMetricBar
        v-if="targets.elevationM !== null && targets.elevationM > 0"
        :label="t('trainingPlan.metrics.elevation')"
        :actual="format.elevation(actual.elevationM)"
        :target="format.elevation(targets.elevationM)"
        :percent="percentOf(actual.elevationM, targets.elevationM)"
      />
    </div>

    <dl class="flex flex-wrap gap-x-6 gap-y-1 text-body">
      <div class="flex gap-2">
        <dt class="text-caption">{{ t('trainingPlan.metrics.distance') }}</dt>
        <dd class="tabular-nums">{{ format.distance(actual.distanceM) }}</dd>
      </div>
      <div class="flex gap-2">
        <dt class="text-caption">{{ t('trainingPlan.metrics.strength') }}</dt>
        <dd class="tabular-nums">{{ actual.strength }} / {{ targets.strength }}</dd>
      </div>
      <div class="flex gap-2">
        <dt class="text-caption">{{ t('trainingPlan.metrics.prehab') }}</dt>
        <dd class="tabular-nums">{{ actual.prehab }} / {{ targets.prehab }}</dd>
      </div>
    </dl>

    <section class="flex flex-col gap-2">
      <h3 class="text-item-title">{{ t('trainingPlan.sessions.title') }}</h3>
      <PlanSessionList :sessions="week.sessions" :extra-sessions="week.extraSessions" />
    </section>

    <p v-if="week.strides || week.notes" class="text-hint">
      <template v-if="week.strides">
        {{ t('trainingPlan.week.strides') }}: {{ week.strides }}.
      </template>
      {{ week.notes }}
    </p>
  </Card>
</template>
