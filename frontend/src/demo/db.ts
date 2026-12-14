/**
 * In-browser state for the GitHub Pages demo (VITE_DEMO=1 builds only).
 *
 * Everything lives in localStorage under one key, so a visitor can click around,
 * reload, and reset. Nothing here is a credential: the "session" is a boolean flag
 * of a fake account that only exists in this browser.
 */

export const DEMO_EMAIL = 'demo@openslot.local'
export const DEMO_PASSWORD = 'demo-password'
export const DEMO_SLUG = 'studio-demo'

const STORAGE_KEY = 'openslot-demo-db'
const SCHEMA_VERSION = 1

export type DemoService = {
  id: number
  name: string
  description: string
  price: number
  duration_minutes: number
  is_active: boolean
}

/** Seeded visits are stored relative to "today" so the demo never goes stale. */
export type DemoAppointment = {
  id: number
  service_id: number
  customer_name: string
  customer_phone: string
  notes: string
  status: 'confirmed' | 'cancelled'
  day_offset?: number
  time?: string
  starts_at?: string
}

export type DemoPayment = {
  id: number
  order_id: string
  kind: 'subscription' | 'topup'
  plan_code: string
  period: 'monthly' | 'annual'
  amount_uah: number
  status: 'pending' | 'confirmed' | 'rejected'
  card_last4: string
  reject_reason: string
  created_at: string
}

export type DemoState = {
  version: number
  signed_in: boolean
  account: { email: string; password: string; full_name: string }
  business: { id: number; name: string; slug: string; timezone: string }
  services: DemoService[]
  appointments: DemoAppointment[]
  bot: {
    token_last4: string
    username: string
    owner_telegram_id: string
    require_channel_sub: boolean
    required_channel_id: string
    required_channel_link: string
  }
  subscription: {
    plan_code: string
    period: 'monthly' | 'annual'
    status: 'trialing' | 'active'
    trial_ends_at: string
    current_period_end: string | null
  }
  wallet_balance_uah: number
  payments: DemoPayment[]
  next_id: number
}

function daysFromNow(days: number): string {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.toISOString()
}

const SEED_SERVICES: Array<[string, string, number, number]> = [
  ['Манікюр з покриттям', 'Класичний манікюр, вирівнювання, гель-лак.', 650, 90],
  ['Педикюр', 'Апаратний педикюр з покриттям.', 800, 90],
  ['Корекція брів', 'Форма, фарбування, догляд.', 350, 45],
  ['Стрижка жіноча', 'Миття, стрижка, укладка.', 550, 60],
]

const SEED_CLIENTS: Array<[string, string]> = [
  ['Олена К.', '+380501112201'],
  ['Ірина М.', '+380671112202'],
  ['Марія С.', '+380931112203'],
  ['Наталія П.', '+380661112204'],
]

/** Mirrors scripts/seed_demo.py: four services, two visits a day for six days. */
export function seedState(): DemoState {
  const services = SEED_SERVICES.map(([name, description, price, minutes], i) => ({
    id: i + 1,
    name,
    description,
    price,
    duration_minutes: minutes,
    is_active: true,
  }))
  const appointments: DemoAppointment[] = []
  for (let offset = 0; offset < 6; offset += 1) {
    ;['11:00', '15:00'].forEach((time, index) => {
      const [name, phone] = SEED_CLIENTS[(offset * 2 + index) % SEED_CLIENTS.length]
      appointments.push({
        id: appointments.length + 1,
        service_id: services[(offset + index) % services.length].id,
        customer_name: name,
        customer_phone: phone,
        notes: '',
        status: 'confirmed',
        day_offset: offset,
        time,
      })
    })
  }
  return {
    version: SCHEMA_VERSION,
    signed_in: false,
    account: { email: DEMO_EMAIL, password: DEMO_PASSWORD, full_name: 'Лілія' },
    business: { id: 1, name: 'Студія Лілія', slug: DEMO_SLUG, timezone: 'Europe/Kyiv' },
    services,
    appointments,
    bot: {
      token_last4: '',
      username: '',
      owner_telegram_id: '',
      require_channel_sub: false,
      required_channel_id: '',
      required_channel_link: '',
    },
    subscription: {
      plan_code: 'pro',
      period: 'monthly',
      status: 'trialing',
      trial_ends_at: daysFromNow(9),
      current_period_end: null,
    },
    wallet_balance_uah: 0,
    payments: [],
    next_id: 100,
  }
}

/** Fresh cabinet for a visitor who registers their own business in the demo. */
export function emptyState(email: string, password: string, fullName: string, businessName: string) {
  const state = seedState()
  state.account = { email, password, full_name: fullName }
  state.business = { ...state.business, name: businessName, slug: 'my-studio' }
  state.services = []
  state.appointments = []
  state.subscription.trial_ends_at = daysFromNow(14)
  return state
}

export function loadState(): DemoState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as DemoState
      if (parsed.version === SCHEMA_VERSION) return parsed
    }
  } catch {
    // Corrupted or foreign value: fall through to a clean seed.
  }
  return seedState()
}

export function saveState(state: DemoState) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
}

export function resetState() {
  localStorage.removeItem(STORAGE_KEY)
}

export function nextId(state: DemoState): number {
  state.next_id += 1
  return state.next_id
}

/** Absolute start time of a visit; seeded ones are anchored to today. */
export function appointmentStart(a: DemoAppointment): Date {
  if (a.starts_at) return new Date(a.starts_at)
  const d = new Date()
  const [h, m] = (a.time ?? '10:00').split(':').map(Number)
  d.setDate(d.getDate() + (a.day_offset ?? 0))
  d.setHours(h, m, 0, 0)
  return d
}
