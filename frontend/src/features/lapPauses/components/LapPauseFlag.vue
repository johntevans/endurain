<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { formatPaceClock } from '@/features/activities/utils/format'

/**
 * Homelab fork: marks a lap the watch was paused during, with the length of
 * the pause on hover.
 */
const props = defineProps<{
  /** Length of the pause, in seconds. */
  seconds: number
}>()

const { t } = useI18n()

const hint = computed(() =>
  t('lapPauses.paused', { time: formatPaceClock(Math.round(props.seconds)) }),
)
</script>

<template>
  <span role="img" class="cursor-help" :aria-label="hint" :title="hint" data-testid="lap-pause"
    >⚠️</span
  >
</template>
