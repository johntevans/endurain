<script setup lang="ts">
/**
 * Homelab fork: switches the activity charts between a distance and a
 * moving-time x-axis.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { StreamXAxis } from '@/features/streamAxis/utils/streamAxis'

import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const axis = defineModel<StreamXAxis>({ required: true })

const { t } = useI18n()

const OPTIONS = [
  { value: 'distance', labelKey: 'activities.metrics.distance' },
  { value: 'time', labelKey: 'activities.metrics.time' },
] as const satisfies ReadonlyArray<{ value: StreamXAxis; labelKey: string }>

/** String proxy for the Tabs primitive, whose model is a plain `string`. */
const axisModel = computed<string>({
  get: () => axis.value,
  set: (value) => {
    const match = OPTIONS.find((option) => option.value === value)
    if (match) {
      axis.value = match.value
    }
  },
})
</script>

<template>
  <Tabs v-model="axisModel">
    <TabsList :aria-label="t('streamAxis.label')">
      <TabsTrigger v-for="option in OPTIONS" :key="option.value" :value="option.value">
        {{ t(option.labelKey) }}
      </TabsTrigger>
    </TabsList>
  </Tabs>
</template>
