/** Appointments-only cabinet JSON — cookie session + CSRF via shared api(). */

import { api } from './auth'

export type ActivationStep = {
  key: string
  done: boolean
  title: string
  hint: string
  href: string
  cta: string
  external?: boolean
}

export type HomeSummary = {
  ok: boolean
  business_id: number
  role: string
  mode: string
  business_name?: string
  public_url: string
  public_path: string
  next_step: ActivationStep | null
  activation_steps: ActivationStep[]
  done_steps: number
  total_steps: number
  setup_percent: number
  services_count: number
  today_appointments_count: number
  tomorrow_appointments_count: number
  bot_connected: boolean
  has_service: boolean
  has_schedule: boolean
  csrf_token?: string | null
  error?: string
}

export type ServiceItem = {
  id: number
  name: string
  description: string
  price: number
  duration_minutes: number
  is_active: boolean
}

export type ServicesResponse = {
  ok: boolean
  business_id: number
  role: string
  services: ServiceItem[]
  max_services: number
  public_url: string
  csrf_token?: string | null
  error?: string
}

export type AppointmentItem = {
  id: number
  starts_at: string | null
  ends_at: string | null
  status: string
  status_label: string
  service_name: string
  customer_name: string
  customer_phone: string
  notes: string
}

export type AppointmentsResponse = {
  ok: boolean
  business_id: number
  role: string
  public_url: string
  timezone: string
  appointments: AppointmentItem[]
  csrf_token?: string | null
  error?: string
}

export function fetchHome() {
  return api<HomeSummary>('/api/cabinet/home')
}

export function fetchServices() {
  return api<ServicesResponse>('/api/cabinet/services')
}

export function createService(payload: {
  name: string
  price: string | number
  duration_minutes: number
  description?: string
}) {
  return api<ServicesResponse & { service: ServiceItem }>('/api/cabinet/services', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchAppointments() {
  return api<AppointmentsResponse>('/api/cabinet/appointments')
}

export type BotSettings = {
  ok: boolean
  business_id: number
  role: string
  username: string
  token_masked: string
  has_bot_token: boolean
  is_active: boolean
  webhook_mode: boolean
  owner_telegram_id: string
  require_channel_sub: boolean
  required_channel_id: string
  required_channel_link: string
  can_channel_gate: boolean
  can_connect_bot: boolean
  public_url: string
  owner_link: string
  message?: string
  csrf_token?: string | null
  error?: string
}

export type BillingPlan = {
  code: string
  name: string
  price_uah: number | null
  price_annual_uah: number | null
  /** Exact amount checkout will charge: plan, current add-ons and discounts. */
  due_month_uah: number | null
  due_annual_uah: number | null
  tagline: string
}

export type BillingSummary = {
  ok: boolean
  business_id: number
  role: string
  plan_code: string
  plan_name: string
  period: string
  channel: string
  channel_label: string
  status: string
  status_label: string
  amount_uah: number | null
  discount_percent: number
  trial_ends_at: string | null
  current_period_end: string | null
  wallet_balance_uah: number
  payment_instructions: string
  card_checkout: boolean
  plans: BillingPlan[]
  recent_payments: Array<{
    id: number
    amount_uah: number
    status: string
    plan_code: string
    kind: string
    card_last4: string
    reject_reason: string
    created_at: string | null
  }>
  csrf_token?: string | null
  error?: string
}

export function fetchBot() {
  return api<BotSettings>('/api/cabinet/bot')
}

export function saveBot(payload: {
  token?: string
  username?: string
  owner_telegram_id?: string
  require_channel_sub?: boolean
  required_channel_id?: string
  required_channel_link?: string
}) {
  return api<BotSettings>('/api/cabinet/bot', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchBilling(params?: { plan?: string; period?: string }) {
  const q = new URLSearchParams()
  if (params?.plan) q.set('plan', params.plan)
  if (params?.period) q.set('period', params.period)
  const qs = q.toString()
  return api<BillingSummary>(`/api/cabinet/billing${qs ? `?${qs}` : ''}`)
}

export type CheckoutRequest =
  | { kind: 'plan'; plan_code: string; period: 'monthly' | 'annual' }
  | { kind: 'topup'; amount_uah: number }

/** Creates a card order; the hosted payment page lives at the returned URL. */
export function startCheckout(payload: CheckoutRequest) {
  return api<{ ok: boolean; redirect: string; error?: string }>(
    '/api/cabinet/billing/checkout',
    { method: 'POST', body: JSON.stringify(payload) },
  )
}
