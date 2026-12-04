<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'
import { CircleCheck, Circle, Plus } from '@lucide/vue'

import type { PlanActivity, PlanSession } from '@/features/trainingPlan/types'

import { usePlanFormat } from '@/features/trainingPlan/composables/usePlanFormat'

/**
 * Homelab fork: a plan week's sessions. A done session links to the activity
 * that did it; extra sessions (workouts beyond the plan) follow.
 */
withDefaults(
  defineProps<{
    sessions: PlanSession[]
    extraSessions?: PlanActivity[]
    /** Show done and to-do marks; off for weeks still ahead. */
    showStatus?: boolean
  }>(),
  { extraSessions: () => [], showStatus: true },
)

const { t } = useI18n()
const format = usePlanFormat()
</script>

<template>
  <p v-if="sessions.length === 0 && extraSessions.length === 0" class="text-hint">
    {{ t('trainingPlan.sessions.none') }}
  </p>
  <ul v-else class="flex flex-col gap-2" data-testid="plan-sessions">
    <li v-for="(session, index) in sessions" :key="index" class="flex items-start gap-2">
      <template v-if="showStatus">
        <CircleCheck
          v-if="session.activity"
          class="mt-0.5 size-4 shrink-0 text-brand"
          :aria-label="t('trainingPlan.sessions.done')"
        />
        <Circle
          v-else
          class="mt-0.5 size-4 shrink-0 text-muted-foreground"
          :aria-label="t('trainingPlan.sessions.todo')"
        />
      </template>
      <div class="flex min-w-0 flex-col">
        <span class="text-body">
          <span class="text-caption">{{ t(`trainingPlan.sessions.kind.${session.kind}`) }}</span>
          · {{ session.label }}
        </span>
        <span class="text-hint">
          <template v-if="session.activity">
            <RouterLink
              :to="{ name: 'activity', params: { id: session.activity.id } }"
              class="text-brand hover:underline"
            >
              {{ format.day(session.activity.date) }}
            </RouterLink>
            · {{ format.time(session.activity.timerS) }}
          </template>
          <template v-else>{{ format.time(session.durationS) }}</template>
          <template v-if="session.excludedFromTotals">
            · {{ t('trainingPlan.sessions.excluded') }}
          </template>
        </span>
      </div>
    </li>
    <li
      v-for="activity in extraSessions"
      :key="`extra-${activity.id}`"
      class="flex items-start gap-2"
    >
      <Plus class="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <div class="flex min-w-0 flex-col">
        <span class="text-body">
          <span class="text-caption">{{ t('trainingPlan.sessions.extra') }}</span>
          · {{ activity.name }}
        </span>
        <span class="text-hint">
          <RouterLink
            :to="{ name: 'activity', params: { id: activity.id } }"
            class="text-brand hover:underline"
          >
            {{ format.day(activity.date) }}
          </RouterLink>
          · {{ format.time(activity.timerS) }}
        </span>
      </div>
    </li>
  </ul>
</template>
