<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Compliance } from '@/features/trainingPlan/types'

import { COMPLIANCE_BG } from '@/features/trainingPlan/utils/trainingPlan'

/**
 * Homelab fork: one target of a plan week as a labelled bar, "actual of
 * target". A finished week colours the bar by how close it came; the current
 * week's bar is plain progress.
 */
const props = defineProps<{
  label: string
  actual: string
  target: string
  /** 0–100. */
  percent: number
  /** Colours a finished week's bar; omitted for plain progress. */
  compliance?: Compliance | null
}>()

const { t } = useI18n()
const barClass = computed(() => (props.compliance ? COMPLIANCE_BG[props.compliance] : 'bg-brand'))
</script>

<template>
  <div class="flex flex-col gap-1">
    <div class="flex items-baseline justify-between gap-2">
      <span class="text-caption">{{ label }}</span>
      <span class="text-body tabular-nums">
        {{ t('trainingPlan.metrics.ofTarget', { actual, target }) }}
      </span>
    </div>
    <div
      class="h-2 w-full overflow-hidden rounded-full bg-muted"
      role="progressbar"
      :aria-valuenow="percent"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-label="t('trainingPlan.metrics.progress', { label, actual, target })"
    >
      <div class="h-full rounded-full" :class="barClass" :style="{ width: `${percent}%` }" />
    </div>
  </div>
</template>
