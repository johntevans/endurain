<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Flag } from '@lucide/vue'

import type { PlanRace, PlanWeek } from '@/features/trainingPlan/types'

import PlanSessionList from '@/features/trainingPlan/components/PlanSessionList.vue'
import { Card } from '@/components/ui/card'
import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'

/** Homelab fork: a week still ahead: its targets, sessions, races and notes. */
defineProps<{
  week: PlanWeek
  races: PlanRace[]
}>()

const { t } = useI18n()
const format = usePlanFormat()
</script>

<template>
  <Card class="flex flex-col gap-3" data-testid="plan-week-card">
    <header class="flex flex-col gap-0.5">
      <h3 class="text-item-title">
        {{ t('trainingPlan.weekNumber', { n: week.number }) }} · {{ format.weekDates(week) }}
      </h3>
      <p v-if="week.phase || week.focus" class="text-hint">
        {{ [week.phase, week.focus].filter(Boolean).join(' · ') }}
      </p>
    </header>

    <ul v-if="races.length" class="flex flex-col gap-1">
      <li
        v-for="race in races"
        :key="race.date + race.name"
        class="flex items-center gap-2 text-body"
      >
        <Flag class="size-4 shrink-0 text-brand" aria-hidden="true" />
        <span>
          {{ race.name }} · {{ format.day(race.date)
          }}<template v-if="race.startTime"> · {{ race.startTime }}</template>
        </span>
      </li>
    </ul>

    <dl class="grid grid-cols-2 gap-x-4 gap-y-1 text-body sm:grid-cols-3">
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.metrics.total') }}</dt>
        <dd class="font-medium tabular-nums">{{ format.time(week.targets.totalS) }}</dd>
      </div>
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.metrics.quality') }}</dt>
        <dd class="tabular-nums">{{ format.time(week.targets.qualityS) }}</dd>
      </div>
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.metrics.longRun') }}</dt>
        <dd class="tabular-nums">
          {{ week.targets.longRunS > 0 ? format.time(week.targets.longRunS) : '–' }}
        </dd>
      </div>
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.metrics.easy') }}</dt>
        <dd class="tabular-nums">{{ format.time(week.targets.easyS) }}</dd>
      </div>
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.metrics.elevation') }}</dt>
        <dd class="tabular-nums">
          {{ week.targets.elevationM !== null ? format.elevation(week.targets.elevationM) : '–' }}
        </dd>
      </div>
      <div class="flex flex-col">
        <dt class="text-caption">{{ t('trainingPlan.past.strengthPrehab') }}</dt>
        <dd class="tabular-nums">{{ week.targets.strength }} / {{ week.targets.prehab }}</dd>
      </div>
    </dl>

    <PlanSessionList :sessions="week.sessions" :show-status="false" />

    <p v-if="week.strides || week.notes" class="text-hint">
      <template v-if="week.strides">
        {{ t('trainingPlan.week.strides') }}: {{ week.strides }}.
      </template>
      {{ week.notes }}
    </p>
  </Card>
</template>
