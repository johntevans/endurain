<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Activity } from '@/features/activities/types'
import type { Units } from '@/features/activities/utils/format'

import { MetricPill } from '@/components/ui/metric-pill'
import { formatPace } from '@/features/activities/utils/format'
import { useActivityGap } from '@/features/activityGap/composables/useActivityGap'

/**
 * Homelab fork: a run's grade-adjusted pace, as a tile beside its average
 * pace. Renders nothing for a run without one (indoor, or no usable streams).
 */
const props = defineProps<{
  activity: Activity
  units: Units
}>()

const { t } = useI18n()
const { data: gapPace } = useActivityGap(() => props.activity)

const tile = computed(() =>
  gapPace.value ? formatPace(gapPace.value, props.activity.activityType, props.units) : null,
)
</script>

<template>
  <MetricPill
    v-if="tile"
    :label="t('activities.laps.gap')"
    :value="tile.value"
    :unit="tile.unit"
    :title="t('activities.laps.gapHint')"
    accent="info"
    data-testid="activity-gap"
  />
</template>
