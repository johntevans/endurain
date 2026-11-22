/**
 * Homelab fork: a run's grade-adjusted pace (GAP). The backend lives in
 * `backend/app/homelab/activity_gap` and stores one GAP per run in the
 * fork-owned `homelab` schema.
 */
import type { Schemas } from '@/types'

/** A run's GAP, as the endpoint returns it. */
export type ActivityGapReadDto = Schemas['ActivityGapRead']
