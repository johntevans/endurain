import { describe, expect, it } from 'vitest'

import type { ActivityLap } from '@/features/activities/types'

import { lapPause, lapTime, wholeSecondLapPause } from '@/features/lapPauses/utils/lapPauses'

function makeLap(totalTimerTime: number | null, totalElapsedTime: number | null): ActivityLap {
  return {
    id: 1,
    totalDistance: 1000,
    totalElapsedTime,
    totalTimerTime,
    enhancedAvgPace: 0.3,
    enhancedAvgSpeed: 1 / 0.3,
    gradeAdjustedAvgPace: null,
    gradeAdjustedAvgSpeed: null,
    totalAscent: null,
    avgHeartRate: null,
    maxHeartRate: null,
    avgCadence: null,
    totalCycles: null,
    intensity: null,
  }
}

describe('lapTime', () => {
  it('is the timer time, else the elapsed time', () => {
    expect(lapTime(makeLap(360, 377))).toBe(360)
    expect(lapTime(makeLap(null, 377))).toBe(377)
    expect(lapTime(makeLap(null, null))).toBeNull()
  })
})

describe('lapPause', () => {
  it('is elapsed time less lap time', () => {
    expect(lapPause(makeLap(360, 377))).toBe(17)
    expect(lapPause(makeLap(360, 361))).toBe(1)
  })

  it('is absent under a second, when elapsed is shorter, or without both times', () => {
    expect(lapPause(makeLap(360, 360))).toBeNull()
    expect(lapPause(makeLap(360, 360.9))).toBeNull()
    expect(lapPause(makeLap(360, 358))).toBeNull()
    expect(lapPause(makeLap(null, 360))).toBeNull()
    expect(lapPause(makeLap(360, null))).toBeNull()
  })
})

describe('wholeSecondLapPause', () => {
  it('agrees with the two times shown in whole seconds', () => {
    // 06:00 and 06:16, though the pause is nearer 17 s.
    expect(wholeSecondLapPause(makeLap(360, 376.9))).toBe(16)
    // 06:40 and 07:10, though the pause is nearer 29 s.
    expect(wholeSecondLapPause(makeLap(400.9, 430.1))).toBe(30)
    expect(wholeSecondLapPause(makeLap(360, 360.9))).toBeNull()
  })
})
