/**
 * Homelab fork: the activity charts' x-axis, by distance or by moving time.
 *
 * Upstream spreads the activity's distance evenly over the sample index, so a
 * stop or a pace change shifts every label after it. Here each sample sits at
 * its real position, worked out from its timestamp:
 *
 * - **Moving time** sums the gaps between samples, leaving out any gap longer
 *   than {@link PAUSE_GAP_SECONDS}: a watch writes no samples while paused, so
 *   the axis ends at the timer time rather than the elapsed time.
 * - **Distance** integrates speed over moving time (GPS positions when there is
 *   no speed stream), scaled so it ends at the activity's recorded distance.
 */
import type { ChartRenderOptions } from '@/composables/useChartProvider'
import type { Activity, ActivityStream, StreamWaypoint } from '@/features/activities/types'
import { formatHmsDuration, type Units } from '@/features/activities/utils/format'
import { STREAM_TYPE } from '@/features/activities/types'

/** What the activity charts plot against. */
export type StreamXAxis = 'distance' | 'time'

/** A gap between samples longer than this is a pause, in seconds. */
export const PAUSE_GAP_SECONDS = 10

/** Clock-friendly tick steps for the time axis, in seconds. */
const TIME_STEPS = [60, 120, 300, 600, 900, 1200, 1800, 3600] as const
const TIME_LONGEST_STEP = 7200

/** Most whole steps on an axis; the axis end adds one more label. */
const MAX_INTERVALS = 5

/** A step tick closer to the axis end than this share of a step is dropped. */
const END_TICK_MIN_GAP = 0.5

/** The lat/lon stream's type (not a chart metric, so absent from `STREAM_TYPE`). */
const GPS_STREAM_TYPE = 7

const METERS_PER_MILE = 1609.34
const EARTH_RADIUS_METERS = 6_371_000

/** A waypoint as stored: every stream sample also carries its UTC timestamp. */
type TimedWaypoint = StreamWaypoint & { time?: string | null }

/** A running total sampled at increasing timestamps (epoch ms). */
interface Cumulative {
  times: number[]
  values: number[]
}

/** Where every sample of an activity sits along both axes. */
export interface StreamTimeline {
  /** Moving seconds since the start at `time` (epoch ms). */
  movingSecondsAt(time: number): number
  /** Metres since the start at `time` (epoch ms). */
  metersAt(time: number): number
  /** Moving seconds at the end. */
  totalMovingSeconds: number
  /** Metres at the end. */
  totalMeters: number
}

/** A chart's numeric x-axis: one value per sample plus how to label it. */
export interface StreamXAxisValues {
  /** X value per sample, in display units (km/mi or seconds). */
  values: number[]
  /** Axis bounds, shared by every chart so they line up. */
  range: { min: number; max: number }
  /** Tick values: whole steps from 0, then the axis end. */
  ticks: number[]
  /** Formats an x value for ticks and tooltips. */
  format: (value: number) => string
  /** Unit appended in the tooltip (`km`, `mi`, or `''` for clock time). */
  unit: string
}

/**
 * Parses a waypoint timestamp to epoch ms. Stored timestamps are UTC, usually
 * without a zone suffix (`2026-12-07T12:45:14`).
 *
 * @param time - The waypoint's `time` field.
 * @returns Epoch ms, or `NaN` when missing or unparseable.
 */
export function parseWaypointTime(time: unknown): number {
  if (typeof time !== 'string' || time.length === 0) {
    return Number.NaN
  }
  const zoned = /(?:Z|[+-]\d\d:?\d\d)$/i.test(time) ? time : `${time}Z`
  return Date.parse(zoned)
}

/** The timestamps of a stream's waypoints, `NaN` where missing. */
function waypointTimes(stream: ActivityStream): number[] {
  return stream.waypoints.map((waypoint) => parseWaypointTime((waypoint as TimedWaypoint).time))
}

/** Seconds between two timestamps that count as moving (0 across a pause). */
function movingSeconds(from: number, to: number): number {
  const seconds = (to - from) / 1000
  return seconds > 0 && seconds <= PAUSE_GAP_SECONDS ? seconds : 0
}

/**
 * Reads a running total at `time`, interpolating between samples and holding
 * the end values outside them.
 */
function valueAt(cumulative: Cumulative, time: number): number {
  const { times, values } = cumulative
  const last = times.length - 1
  if (last < 0) {
    return 0
  }
  if (time <= times[0]!) {
    return values[0]!
  }
  if (time >= times[last]!) {
    return values[last]!
  }
  let low = 0
  let high = last
  while (high - low > 1) {
    const mid = (low + high) >> 1
    if (times[mid]! <= time) {
      low = mid
    } else {
      high = mid
    }
  }
  const span = times[high]! - times[low]!
  const fraction = span > 0 ? (time - times[low]!) / span : 0
  return values[low]! + (values[high]! - values[low]!) * fraction
}

/** Moving time across the union of every stream's timestamps. */
function movingTimeCumulative(streams: ActivityStream[]): Cumulative {
  const unique = new Set<number>()
  for (const stream of streams) {
    for (const time of waypointTimes(stream)) {
      if (Number.isFinite(time)) {
        unique.add(time)
      }
    }
  }
  const times = [...unique].sort((a, b) => a - b)
  const values: number[] = []
  let total = 0
  times.forEach((time, index) => {
    if (index > 0) {
      total += movingSeconds(times[index - 1]!, time)
    }
    values.push(total)
  })
  return { times, values }
}

/**
 * Distance from the speed stream: trapezoids of speed over moving time.
 * `null` without usable speed samples.
 */
function speedDistance(stream: ActivityStream | undefined): Cumulative | null {
  if (!stream) {
    return null
  }
  const times: number[] = []
  const speeds: number[] = []
  stream.waypoints.forEach((waypoint) => {
    const time = parseWaypointTime((waypoint as TimedWaypoint).time)
    const vel = waypoint.vel
    if (Number.isFinite(time) && typeof vel === 'number' && Number.isFinite(vel) && vel >= 0) {
      times.push(time)
      speeds.push(vel)
    }
  })
  if (times.length < 2) {
    return null
  }
  const values = [0]
  for (let i = 1; i < times.length; i += 1) {
    const seconds = movingSeconds(times[i - 1]!, times[i]!)
    values.push(values[i - 1]! + ((speeds[i - 1]! + speeds[i]!) / 2) * seconds)
  }
  return { times, values }
}

/** Great-circle distance in metres. */
function haversine(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180
  const dLat = (lat2 - lat1) * rad
  const dLon = (lon2 - lon1) * rad
  const a =
    Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2
  return 2 * EARTH_RADIUS_METERS * Math.asin(Math.min(1, Math.sqrt(a)))
}

/** Distance along the GPS track. `null` without usable positions. */
function gpsDistance(stream: ActivityStream | undefined): Cumulative | null {
  if (!stream) {
    return null
  }
  const times: number[] = []
  const values: number[] = []
  let previous: { lat: number; lon: number } | null = null
  let total = 0
  for (const waypoint of stream.waypoints) {
    const time = parseWaypointTime((waypoint as TimedWaypoint).time)
    const { lat, lon } = waypoint
    if (!Number.isFinite(time) || typeof lat !== 'number' || typeof lon !== 'number') {
      continue
    }
    if (previous) {
      total += haversine(previous.lat, previous.lon, lat, lon)
    }
    previous = { lat, lon }
    times.push(time)
    values.push(total)
  }
  return times.length < 2 ? null : { times, values }
}

/** Scales a running total so it ends at `target`. */
function scaledTo(cumulative: Cumulative, target: number): Cumulative {
  const end = cumulative.values[cumulative.values.length - 1] ?? 0
  if (!(target > 0) || !(end > 0)) {
    return cumulative
  }
  const factor = target / end
  return { times: cumulative.times, values: cumulative.values.map((value) => value * factor) }
}

/**
 * Builds the activity's timeline: moving time and distance at any timestamp.
 *
 * @param streams - The activity's streams.
 * @param activity - The activity (its recorded distance).
 * @param useSpeed - Whether distance may follow the speed and GPS streams. Pass
 *   `false` when the viewer may not see pace or speed: distance then grows
 *   evenly with moving time, which reveals neither.
 * @returns The timeline, or `null` when the samples carry no timestamps.
 */
export function buildStreamTimeline(
  streams: ActivityStream[],
  activity: Activity,
  useSpeed: boolean,
): StreamTimeline | null {
  const moving = movingTimeCumulative(streams)
  const totalMovingSeconds = moving.values[moving.values.length - 1] ?? 0
  if (moving.times.length < 2 || totalMovingSeconds <= 0) {
    return null
  }

  const byType = (type: number) => streams.find((stream) => stream.streamType === type)
  const measured = useSpeed
    ? (speedDistance(byType(STREAM_TYPE.velocity)) ?? gpsDistance(byType(GPS_STREAM_TYPE)))
    : null
  const distance =
    measured !== null && (measured.values[measured.values.length - 1] ?? 0) > 0
      ? scaledTo(measured, activity.distance)
      : scaledTo(moving, activity.distance > 0 ? activity.distance : 0)
  const totalMeters = activity.distance > 0 ? activity.distance : 0

  return {
    movingSecondsAt: (time) => valueAt(moving, time),
    metersAt: (time) => (totalMeters > 0 ? valueAt(distance, time) : 0),
    totalMovingSeconds,
    totalMeters,
  }
}

/** Formats a distance with up to two decimals, trailing zeros dropped. */
function formatDistanceTick(value: number): string {
  return String(Number(value.toFixed(2)))
}

/** Picks a clock-friendly tick step for a time axis of `total` seconds. */
export function timeAxisStep(total: number): number {
  return TIME_STEPS.find((step) => total / step <= MAX_INTERVALS) ?? TIME_LONGEST_STEP
}

/** Picks a 1, 2 or 5 × 10ⁿ tick step for a distance axis of `total` km/mi. */
export function distanceAxisStep(total: number): number {
  if (!(total > 0)) {
    return 1
  }
  const magnitude = 10 ** Math.floor(Math.log10(total / MAX_INTERVALS))
  for (const multiple of [1, 2, 5, 10]) {
    if (total / (multiple * magnitude) <= MAX_INTERVALS) {
      return multiple * magnitude
    }
  }
  return 10 * magnitude
}

/**
 * Ticks for an axis from 0 to `max`: every whole `step`, then `max` itself,
 * dropping the last step when its label would crowd the end's.
 *
 * @param max - The axis end.
 * @param step - The tick step.
 * @returns Ascending tick values.
 */
export function axisTicks(max: number, step: number): number[] {
  const ticks: number[] = []
  for (let value = 0; value < max - step * END_TICK_MIN_GAP; value += step) {
    ticks.push(Number(value.toFixed(6)))
  }
  if (max > 0) {
    ticks.push(max)
  }
  return ticks
}

/**
 * Places a stream's samples on the chosen axis.
 *
 * @param stream - The stream being charted.
 * @param timeline - The activity's timeline.
 * @param axis - Distance or moving time.
 * @param units - The user's unit system.
 * @returns The x values and axis labelling, or `null` when a sample has no
 *   timestamp (the chart then keeps upstream's evenly spread axis).
 */
export function streamXAxisValues(
  stream: ActivityStream,
  timeline: StreamTimeline,
  axis: StreamXAxis,
  units: Units,
): StreamXAxisValues | null {
  const times = waypointTimes(stream)
  if (times.some((time) => !Number.isFinite(time))) {
    return null
  }
  if (axis === 'time') {
    const max = timeline.totalMovingSeconds
    return {
      values: times.map((time) => timeline.movingSecondsAt(time)),
      range: { min: 0, max },
      ticks: axisTicks(max, timeAxisStep(max)),
      format: (value) => formatHmsDuration(Math.round(value)),
      unit: '',
    }
  }
  const perUnit = units === 'imperial' ? METERS_PER_MILE : 1000
  const max = timeline.totalMeters / perUnit
  return {
    values: times.map((time) => timeline.metersAt(time) / perUnit),
    range: { min: 0, max },
    ticks: axisTicks(max, distanceAxisStep(max)),
    format: formatDistanceTick,
    unit: units === 'imperial' ? 'mi' : 'km',
  }
}

/** The axis the charts use plus the timeline that places samples on it. */
export interface StreamAxisChoice {
  axis: StreamXAxis
  timeline: StreamTimeline
}

/**
 * Resolves the charts' axis for an activity: distance falls back to time when
 * the activity has no distance.
 *
 * @param streams - The activity's streams.
 * @param activity - The activity.
 * @param isMetricVisible - The viewer's per-metric visibility.
 * @param axis - The axis asked for.
 * @returns The axis and timeline, or `null` when samples carry no timestamps.
 */
export function resolveStreamAxis(
  streams: ActivityStream[],
  activity: Activity,
  isMetricVisible: (metric: 'velocity' | 'pace') => boolean,
  axis: StreamXAxis,
): StreamAxisChoice | null {
  const useSpeed = isMetricVisible('velocity') && isMetricVisible('pace')
  const timeline = buildStreamTimeline(streams, activity, useSpeed)
  if (!timeline) {
    return null
  }
  return { axis: activity.distance > 0 ? axis : 'time', timeline }
}

/**
 * Puts a stream chart on the chosen axis, or leaves it as built when there is
 * no axis choice or the stream lacks timestamps.
 *
 * @param render - The chart's render options.
 * @param stream - The stream it plots.
 * @param choice - The resolved axis, or `null`.
 * @param units - The user's unit system.
 * @returns The render options with numeric x values.
 */
export function applyStreamXAxis(
  render: ChartRenderOptions,
  stream: ActivityStream,
  choice: StreamAxisChoice | null,
  units: Units,
): ChartRenderOptions {
  const x = choice ? streamXAxisValues(stream, choice.timeline, choice.axis, units) : null
  if (!x) {
    return render
  }
  return {
    ...render,
    xValues: x.values,
    xRange: x.range,
    xTicks: x.ticks,
    xFormat: x.format,
    xUnit: x.unit,
  }
}
