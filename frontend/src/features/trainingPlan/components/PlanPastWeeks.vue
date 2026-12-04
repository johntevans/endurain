<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import type { Compliance, PlanWeek } from '@/features/trainingPlan/types'

import { Card } from '@/components/ui/card'
import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'
import { COMPLIANCE_BG, compliance, sessionCount } from '@/features/trainingPlan/utils/trainingPlan'

/**
 * Homelab fork: finished weeks against their targets, latest first. Each
 * time is "actual / target" with a dot for how close it came, either way.
 */
defineProps<{ weeks: PlanWeek[] }>()

const { t } = useI18n()
const format = usePlanFormat()

const BANDS: Compliance[] = ['on', 'near', 'off']

/** The week's scored times: total, quality and long run. */
function timeCells(week: PlanWeek) {
  return [
    { key: 'total', actual: week.actual.totalS, target: week.targets.totalS },
    { key: 'quality', actual: week.actual.qualityS, target: week.targets.qualityS },
    { key: 'long', actual: week.actual.longRun?.timerS ?? 0, target: week.targets.longRunS },
  ].map((cell) => ({ ...cell, band: compliance(cell.actual, cell.target) }))
}
</script>

<template>
  <Card class="flex flex-col gap-3">
    <h2 class="text-card-heading">{{ t('trainingPlan.past.title') }}</h2>
    <p v-if="weeks.length === 0" class="text-hint">{{ t('trainingPlan.past.none') }}</p>
    <template v-else>
      <div class="overflow-x-auto">
        <table class="w-full border-collapse text-body" data-testid="plan-past-weeks">
          <thead>
            <tr class="border-b border-border">
              <th scope="col" class="py-2 pe-3 text-start text-caption">
                {{ t('trainingPlan.past.week') }}
              </th>
              <th scope="col" class="px-3 py-2 text-end text-caption">
                {{ t('trainingPlan.metrics.total') }}
              </th>
              <th scope="col" class="px-3 py-2 text-end text-caption">
                {{ t('trainingPlan.metrics.quality') }}
              </th>
              <th scope="col" class="px-3 py-2 text-end text-caption">
                {{ t('trainingPlan.metrics.longRun') }}
              </th>
              <th scope="col" class="hidden px-3 py-2 text-end text-caption sm:table-cell">
                {{ t('trainingPlan.metrics.sessions') }}
              </th>
              <th scope="col" class="hidden px-3 py-2 text-end text-caption sm:table-cell">
                {{ t('trainingPlan.past.miles') }}
              </th>
              <th scope="col" class="hidden py-2 ps-3 text-end text-caption md:table-cell">
                {{ t('trainingPlan.past.strengthPrehab') }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="week in weeks"
              :key="week.number"
              class="border-b border-border last:border-0"
            >
              <td class="py-2 pe-3 whitespace-nowrap">
                <span class="font-medium">{{ week.number }}</span>
                <span class="text-hint"> · {{ format.weekDates(week) }}</span>
              </td>
              <td
                v-for="cell in timeCells(week)"
                :key="cell.key"
                class="px-3 py-2 text-end whitespace-nowrap tabular-nums"
              >
                <template v-if="cell.band">
                  <span
                    class="me-1.5 inline-block size-2 rounded-full align-middle"
                    :class="COMPLIANCE_BG[cell.band]"
                    :title="t(`trainingPlan.compliance.${cell.band}`)"
                    :aria-label="t(`trainingPlan.compliance.${cell.band}`)"
                    role="img"
                  />{{ format.time(cell.actual) }}
                  <span class="text-hint">/ {{ format.time(cell.target) }}</span>
                </template>
                <span v-else class="text-hint">–</span>
              </td>
              <td class="hidden px-3 py-2 text-end tabular-nums sm:table-cell">
                {{ sessionCount(week).done }} / {{ sessionCount(week).planned }}
              </td>
              <td class="hidden px-3 py-2 text-end whitespace-nowrap tabular-nums sm:table-cell">
                {{ format.distance(week.actual.distanceM) }}
              </td>
              <td class="hidden py-2 ps-3 text-end tabular-nums md:table-cell">
                {{ week.actual.strength }}/{{ week.targets.strength }} · {{ week.actual.prehab }}/{{
                  week.targets.prehab
                }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="flex flex-wrap items-center gap-x-4 gap-y-1 text-hint">
        <span v-for="band in BANDS" :key="band" class="flex items-center gap-1.5">
          <span class="size-2 rounded-full" :class="COMPLIANCE_BG[band]" aria-hidden="true" />
          {{ t(`trainingPlan.compliance.${band}`) }}
        </span>
        <span>{{ t('trainingPlan.past.legend') }}</span>
      </p>
    </template>
  </Card>
</template>
