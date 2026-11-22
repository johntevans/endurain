// Homelab fork: the activity page's grade-adjusted pace tile.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

import { apiFetch } from '@/services/http'
import i18n from '@/i18n'
import { useAuthStore } from '@/features/auth/stores/auth'
import ActivityMetricsGrid from '@/features/activities/components/ActivityMetricsGrid.vue'
import ActivityGapPill from '@/features/activityGap/components/ActivityGapPill.vue'

import { makeActivity } from './fixtures/activity'

vi.mock('@/features/auth/composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ data: { value: null } }),
}))
vi.mock('@/services/http', () => ({ apiFetch: vi.fn<typeof apiFetch>() }))

const visibility = {
  pace: true,
  speed: true,
  hr: true,
  power: true,
  cadence: true,
  elevation: true,
}

beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
})

function globalOptions(authenticated = true) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().isAuthenticated = authenticated
  return {
    plugins: [
      i18n,
      pinia,
      [
        VueQueryPlugin,
        { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
      ],
    ] as never,
  }
}

async function mountPill(
  gapPace: number | null,
  {
    authenticated = true,
    activityType = 1,
  }: { authenticated?: boolean; activityType?: number } = {},
) {
  vi.mocked(apiFetch).mockResolvedValue({ activity_id: 1, gap_pace: gapPace })
  const wrapper = mount(ActivityGapPill, {
    props: { activity: makeActivity({ activityType }), units: 'imperial' },
    global: globalOptions(authenticated),
  })
  await flushPromises()
  return wrapper
}

const tile = '[data-testid="activity-gap"]'

describe('ActivityGapPill (homelab fork)', () => {
  it("shows a run's GAP as a pace in the viewer's units", async () => {
    // 9:40/mi.
    const wrapper = await mountPill(580 / 1609.344)
    expect(vi.mocked(apiFetch).mock.calls[0]?.[0]).toBe('/homelab/activity_gap?activity_id=1')
    expect(wrapper.get(tile).text()).toContain('GAP')
    expect(wrapper.get(tile).text()).toContain('9:40')
    expect(wrapper.get(tile).text()).toContain('/mi')
    expect(wrapper.get(tile).attributes('title')).toContain('Grade-adjusted pace')
  })

  it('reads the public endpoint when signed out', async () => {
    await mountPill(0.36, { authenticated: false })
    const [path, init] = vi.mocked(apiFetch).mock.calls[0] ?? []
    expect(path).toBe('/public/homelab/activity_gap?activity_id=1')
    expect(init).toMatchObject({ auth: false })
  })

  it('renders nothing for a run without one', async () => {
    const wrapper = await mountPill(null)
    expect(wrapper.find(tile).exists()).toBe(false)
  })

  it('sends no request for anything but a run', async () => {
    const wrapper = await mountPill(0.36, { activityType: 4 })
    expect(apiFetch).not.toHaveBeenCalled()
    expect(wrapper.find(tile).exists()).toBe(false)
  })
})

describe('ActivityMetricsGrid slots (homelab fork)', () => {
  function mountGrid(slots: Record<string, string>, pace = true) {
    return mount(ActivityMetricsGrid, {
      props: {
        activity: makeActivity({ pace: 0.36 }),
        units: 'imperial',
        visibility: { ...visibility, pace },
      },
      slots,
      global: globalOptions(),
    })
  }

  it('puts the after-pace slot directly after the pace tile', () => {
    const grid = mountGrid({ 'after-pace': '<p data-testid="extra">x</p>' })
    expect(grid.get('[data-testid="extra"]').element.previousElementSibling?.textContent).toContain(
      'Avg pace',
    )
  })

  it('drops the slot with a hidden pace tile', () => {
    const grid = mountGrid({ 'after-pace': '<p data-testid="extra">x</p>' }, false)
    expect(grid.find('[data-testid="extra"]').exists()).toBe(false)
  })

  it('shows no GAP where the slot is not filled, as on the home feed', async () => {
    const grid = mountGrid({})
    await flushPromises()
    expect(grid.find(tile).exists()).toBe(false)
    expect(apiFetch).not.toHaveBeenCalled()
  })
})
