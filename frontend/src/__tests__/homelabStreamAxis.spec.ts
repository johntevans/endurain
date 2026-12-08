/** Homelab fork: the activity charts' distance / moving-time x-axis. */
import { describe, expect, it } from 'vitest'

import type { ActivityStream, StreamWaypoint } from '@/features/activities/types'

import { buildStreamCharts } from '@/features/activities/utils/streams'
import {
  axisTicks,
  buildStreamTimeline,
  distanceAxisStep,
  parseWaypointTime,
  resolveStreamAxis,
  streamXAxisValues,
  timeAxisStep,
} from '@/features/streamAxis/utils/streamAxis'
import { buildChartConfiguration } from '@/providers/chartJsChartProvider'

import { makeActivity } from './fixtures/activity'

const START = Date.parse('2026-12-07T12:00:00Z')

/** `HH:MM:SS` after the start, stored the way the backend does (no zone). */
function at(seconds: number): string {
  return new Date(START + seconds * 1000).toISOString().slice(0, 19)
}

function stream(
  streamType: number,
  samples: Array<[number, Partial<StreamWaypoint>]>,
): ActivityStream {
  return {
    id: streamType,
    streamType,
    waypoints: samples.map(([seconds, fields]) => ({ ...fields, time: at(seconds) })),
    hrZones: null,
  }
}

const visible = () => true

describe('parseWaypointTime', () => {
  it('reads a zoneless timestamp as UTC', () => {
    expect(parseWaypointTime('2026-12-07T12:00:00')).toBe(START)
  })

  it('keeps an explicit zone', () => {
    expect(parseWaypointTime('2026-12-07T13:00:00+01:00')).toBe(START)
  })

  it('is NaN without a timestamp', () => {
    expect(parseWaypointTime(undefined)).toBeNaN()
    expect(parseWaypointTime('')).toBeNaN()
  })
})

describe('buildStreamTimeline', () => {
  // 0–4 s running at 2 m/s, a 60 s pause, then 64–68 s at 4 m/s.
  const vel = stream(5, [
    [0, { vel: 2 }],
    [1, { vel: 2 }],
    [2, { vel: 2 }],
    [3, { vel: 2 }],
    [4, { vel: 2 }],
    [64, { vel: 4 }],
    [65, { vel: 4 }],
    [66, { vel: 4 }],
    [67, { vel: 4 }],
    [68, { vel: 4 }],
  ])

  it('leaves pauses out of moving time', () => {
    const timeline = buildStreamTimeline([vel], makeActivity({ distance: 24 }), true)
    expect(timeline?.totalMovingSeconds).toBe(8)
    expect(timeline?.movingSecondsAt(START + 64_000)).toBe(4)
  })

  it('integrates speed for distance, scaled to the recorded distance', () => {
    // Raw: 4 s × 2 m/s + 4 s × 4 m/s = 24 m; recorded 48 m doubles it.
    const timeline = buildStreamTimeline([vel], makeActivity({ distance: 48 }), true)
    expect(timeline?.metersAt(START + 4_000)).toBeCloseTo(16)
    expect(timeline?.metersAt(START + 68_000)).toBeCloseTo(48)
  })

  it('spreads distance evenly over moving time when speed is hidden', () => {
    const timeline = buildStreamTimeline([vel], makeActivity({ distance: 48 }), false)
    expect(timeline?.metersAt(START + 4_000)).toBeCloseTo(24)
  })

  it('falls back to GPS positions without a speed stream', () => {
    // 0.001° of latitude ≈ 111.2 m per sample.
    const gps = stream(7, [
      [0, { lat: 0, lon: 0 }],
      [1, { lat: 0.001, lon: 0 }],
      [2, { lat: 0.002, lon: 0 }],
      [3, { lat: 0.004, lon: 0 }],
    ])
    const timeline = buildStreamTimeline([gps], makeActivity({ distance: 400 }), true)
    expect(timeline?.metersAt(START + 2_000)).toBeCloseTo(200)
  })

  it('is null without timestamps', () => {
    const untimed: ActivityStream = {
      id: 1,
      streamType: 1,
      waypoints: [{ hr: 120 }],
      hrZones: null,
    }
    expect(buildStreamTimeline([untimed], makeActivity(), true)).toBeNull()
  })
})

describe('streamXAxisValues', () => {
  const vel = stream(5, [
    [0, { vel: 2 }],
    [500, { vel: 2 }],
    [1000, { vel: 2 }],
  ])
  const hr = stream(1, [
    [0, { hr: 120 }],
    [500, { hr: 140 }],
    [1000, { hr: 150 }],
  ])

  it('places samples by distance in the display unit', () => {
    // Gaps over 10 s are pauses, so make them 1 s apart instead.
    const close = stream(5, [
      [0, { vel: 2 }],
      [1, { vel: 2 }],
      [2, { vel: 2 }],
    ])
    const timeline = buildStreamTimeline([close], makeActivity({ distance: 2000 }), true)!
    const x = streamXAxisValues(close, timeline, 'distance', 'metric')
    expect(x?.values).toEqual([0, 1, 2])
    expect(x?.range).toEqual({ min: 0, max: 2 })
    expect(x?.ticks).toEqual([0, 0.5, 1, 1.5, 2])
    expect(x?.unit).toBe('km')
    expect(x?.format(1.25)).toBe('1.25')
  })

  it('has no timeline when every gap is a pause', () => {
    expect(buildStreamTimeline([vel, hr], makeActivity({ distance: 2000 }), true)).toBeNull()
  })

  it('is null when the stream has no timestamps', () => {
    const close = stream(5, [
      [0, { vel: 2 }],
      [1, { vel: 2 }],
    ])
    const timeline = buildStreamTimeline([close], makeActivity(), true)!
    const untimed: ActivityStream = {
      id: 1,
      streamType: 1,
      waypoints: [{ hr: 120 }],
      hrZones: null,
    }
    expect(streamXAxisValues(untimed, timeline, 'time', 'metric')).toBeNull()
  })
})

describe('timeAxisStep', () => {
  it('picks a clock-friendly step with at most five intervals', () => {
    expect(timeAxisStep(300)).toBe(60)
    expect(timeAxisStep(3900)).toBe(900)
    expect(timeAxisStep(5900)).toBe(1200)
    expect(timeAxisStep(7000)).toBe(1800)
    expect(timeAxisStep(9000)).toBe(1800)
  })
})

describe('distanceAxisStep', () => {
  it('picks a 1-2-5 step with at most five intervals', () => {
    expect(distanceAxisStep(17.91)).toBe(5)
    expect(distanceAxisStep(8)).toBe(2)
    expect(distanceAxisStep(4.2)).toBe(1)
    expect(distanceAxisStep(42.2)).toBe(10)
    expect(distanceAxisStep(0.8)).toBe(0.2)
  })
})

describe('axisTicks', () => {
  it('ticks every step, then the end', () => {
    expect(axisTicks(6611, 1800)).toEqual([0, 1800, 3600, 5400, 6611])
  })

  it('drops a step tick that would crowd the end', () => {
    expect(axisTicks(16.2, 5)).toEqual([0, 5, 10, 16.2])
  })

  it('keeps an end that falls on a step once', () => {
    expect(axisTicks(20, 5)).toEqual([0, 5, 10, 15, 20])
  })
})

describe('resolveStreamAxis', () => {
  const hr = stream(1, [
    [0, { hr: 120 }],
    [1, { hr: 130 }],
  ])

  it('falls back to time when the activity has no distance', () => {
    expect(resolveStreamAxis([hr], makeActivity({ distance: 0 }), visible, 'distance')?.axis).toBe(
      'time',
    )
  })
})

describe('buildStreamCharts with an axis', () => {
  const samples = Array.from({ length: 11 }, (_, i) => i)
  const streams = [
    stream(
      1,
      samples.map((i) => [i, { hr: 120 + i }]),
    ),
    stream(
      5,
      samples.map((i) => [i, { vel: 3 }]),
    ),
  ]
  const activity = makeActivity({ distance: 1000, activityType: 4 })

  it('defaults to distance', () => {
    const [hrChart] = buildStreamCharts(streams, activity, 'metric', visible)
    expect(hrChart?.render.xUnit).toBe('km')
    expect(hrChart?.render.xValues?.[10]).toBeCloseTo(1)
  })

  it('switches to moving time', () => {
    const [hrChart] = buildStreamCharts(streams, activity, 'metric', visible, 'time')
    expect(hrChart?.render.xValues?.[10]).toBe(10)
    expect(hrChart?.render.xFormat?.(10)).toBe('00:10')
  })

  it('keeps the evenly spread axis for samples without timestamps', () => {
    const untimed: ActivityStream = {
      id: 1,
      streamType: 1,
      waypoints: [{ hr: 120 }, { hr: 130 }],
      hrZones: null,
    }
    const [hrChart] = buildStreamCharts([untimed], activity, 'metric', visible)
    expect(hrChart?.render.xValues).toBeUndefined()
    expect(hrChart?.render.labels).toEqual(['0.0', '1.0'])
  })
})

describe('buildChartConfiguration with xValues', () => {
  it('draws {x, y} points on a linear axis with formatted ticks', () => {
    const config = buildChartConfiguration({
      kind: 'line',
      series: [{ label: 'HR', data: [120, 130] }],
      xValues: [0, 1.5],
      xRange: { min: 0, max: 1.5 },
      xTicks: [0, 1, 1.5],
      xFormat: (value) => `${value}!`,
    })
    expect(config.data.datasets[0]?.data).toEqual([
      { x: 0, y: 120 },
      { x: 1.5, y: 130 },
    ])
    const x = config.options?.scales?.x as {
      type: string
      min: number
      max: number
      ticks: { callback: (value: number) => string }
      afterBuildTicks: (axis: { ticks: Array<{ value: number }> }) => void
    }
    expect(x.type).toBe('linear')
    expect(x.max).toBe(1.5)
    expect(x.ticks.callback(1.5)).toBe('1.5!')
    const axis = { ticks: [{ value: 0.5 }] }
    x.afterBuildTicks(axis)
    expect(axis.ticks.map((tick) => tick.value)).toEqual([0, 1, 1.5])
  })
})
