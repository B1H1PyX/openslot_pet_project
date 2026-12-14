/**
 * In-browser stand-in for the FastAPI JSON endpoints, used only by VITE_DEMO=1 builds.
 *
 * `api()` in src/api/auth.ts hands every request here instead of calling fetch(), and
 * gets a normal Response back, so the pages run unchanged. Behaviour follows the real
 * backend where a visitor can see it: plan prices, service limits, the sandbox gateway's
 * test cards and its Ukrainian error messages.
 */

import {
  DEMO_EMAIL,
  DEMO_PASSWORD,
  appointmentStart,
  emptyState,
  loadState,
  nextId,
  saveState,
  seedState,
} from './db'
import type { DemoAppointment, DemoPayment, DemoService, DemoState } from './db'

type Json = Record<string, unknown>
type Result = { status: number; body: Json }

const LATENCY_MS = 120

const PLANS = [
  { code: 'start', name: 'Start', price: 0, max_services: 1, tagline: 'Безкоштовний мінімум після trial — з брендингом OpenSlot' },
  { code: 'basic', name: 'Basic', price: 399, max_services: 5, tagline: 'Один майстер, бутик чи кавʼярня: фото, нагадування, відгуки' },
  { code: 'pro', name: 'Pro', price: 799, max_services: 15, tagline: 'Салон, магазин чи кафе: база клієнтів і лист очікування' },
  { code: 'plus', name: 'Plus', price: 1299, max_services: 40, tagline: 'Студія, магазин або кафе з командою: свій бренд' },
  { code: 'business', name: 'Business', price: null, max_services: 200, tagline: 'Мережі салонів, магазинів і закладів — індивідуально' },
] as const

// Annual prepay: pay for 10 months, get 12 (settings.annual_months_free = 2).
const ANNUAL_MONTHS_PAID = 10

const SUB_STATUS_LABELS: Record<string, string> = {
  trialing: 'Пробний період',
  active: 'Активна',
}

// Same numbers as backend/app/services/payments/sandbox.py.
const DECLINE_CARDS: Record<string, string> = {
  '4000000000000002': 'Банк відхилив платіж',
  '4000000000009995': 'Недостатньо коштів на картці',
  '4000000000000069': 'Картка прострочена',
}

export const TEST_CARDS: Array<[string, string]> = [
  ['4242 4242 4242 4242', 'успішна оплата'],
  ['5555 5555 5555 4444', 'успішна оплата (Mastercard)'],
  ['4000 0000 0000 0002', 'відмова банку'],
  ['4000 0000 0000 9995', 'недостатньо коштів'],
]

const OPEN_HOUR = 10
const CLOSE_HOUR = 19
const SLOT_STEP_MIN = 30

function ok(body: Json): Result {
  return { status: 200, body: { ok: true, ...body } }
}

function fail(status: number, error: string): Result {
  return { status, body: { ok: false, error } }
}

function basePath(): string {
  return import.meta.env.BASE_URL
}

function publicPath(state: DemoState): string {
  return `${basePath()}b/${state.business.slug}`
}

function publicUrl(state: DemoState): string {
  return `${window.location.origin}${publicPath(state)}`
}

function planOf(code: string) {
  return PLANS.find((p) => p.code === code) ?? PLANS[2]
}

function annual(price: number | null): number | null {
  return price == null ? null : price * ANNUAL_MONTHS_PAID
}

function ctx(state: DemoState): Json {
  return { business_id: state.business.id, role: 'owner', mode: 'appointments', csrf_token: 'demo' }
}

function session(state: DemoState): Json {
  if (!state.signed_in) {
    return {
      ok: true,
      authenticated: false,
      user: null,
      business_id: null,
      role: null,
      mode: null,
      businesses: [],
    }
  }
  return {
    ok: true,
    authenticated: true,
    user: { id: 1, email: state.account.email, full_name: state.account.full_name },
    ...ctx(state),
    businesses: [
      { id: state.business.id, name: state.business.name, role: 'owner', is_current: true },
    ],
  }
}

function serviceDto(s: DemoService): Json {
  return { ...s }
}

function serviceById(state: DemoState, id: number): DemoService | undefined {
  return state.services.find((s) => s.id === id)
}

function appointmentEnd(state: DemoState, a: DemoAppointment): Date {
  const minutes = serviceById(state, a.service_id)?.duration_minutes ?? 60
  return new Date(appointmentStart(a).getTime() + minutes * 60_000)
}

function upcoming(state: DemoState): DemoAppointment[] {
  const now = Date.now()
  return state.appointments
    .filter((a) => a.status === 'confirmed' && appointmentEnd(state, a).getTime() >= now)
    .sort((a, b) => appointmentStart(a).getTime() - appointmentStart(b).getTime())
}

function sameDay(a: Date, b: Date): boolean {
  return a.toDateString() === b.toDateString()
}

function luhnValid(number: string): boolean {
  if (!/^\d{12,19}$/.test(number)) return false
  let total = 0
  ;[...number].reverse().forEach((char, index) => {
    let digit = Number(char)
    if (index % 2 === 1) {
      digit *= 2
      if (digit > 9) digit -= 9
    }
    total += digit
  })
  return total % 10 === 0
}

/** Returns an error message in Ukrainian, or null when the card input is well-formed. */
function validateCard(number: string, expiry: string, cvv: string): string | null {
  if (!luhnValid(number)) return 'Невірний номер картки'
  const parts = expiry.trim().split(/[/\s.-]+/).filter(Boolean)
  if (parts.length !== 2 || !parts.every((p) => /^\d+$/.test(p))) return 'Термін дії у форматі ММ/РР'
  const month = Number(parts[0])
  let year = Number(parts[1])
  if (year < 100) year += 2000
  if (month < 1 || month > 12) return 'Невірний місяць у терміні дії'
  const today = new Date()
  if (year < today.getFullYear() || (year === today.getFullYear() && month < today.getMonth() + 1)) {
    return 'Термін дії картки минув'
  }
  if (!/^\d{3,4}$/.test(cvv.trim())) return 'CVV — 3 або 4 цифри'
  return null
}

// ---------------------------------------------------------------- auth

function login(state: DemoState, body: Json): Result {
  const email = String(body.email ?? '').trim().toLowerCase()
  const password = String(body.password ?? '')
  let current = state
  if (email === DEMO_EMAIL && password === DEMO_PASSWORD && state.account.email !== DEMO_EMAIL) {
    // The visitor registered their own studio earlier: the demo login brings Lilia back.
    current = seedState()
  } else if (email !== current.account.email || password !== current.account.password) {
    return { status: 401, body: { ok: false, authenticated: false, error: 'Невірний email або пароль' } }
  }
  current.signed_in = true
  saveState(current)
  return { status: 200, body: session(current) }
}

function register(body: Json): Result {
  const email = String(body.email ?? '').trim().toLowerCase()
  const password = String(body.password ?? '')
  const businessName = String(body.business_name ?? '').trim()
  if (!email.includes('@')) return fail(400, 'Вкажіть коректний email')
  if (password.length < 8) return fail(400, 'Пароль — щонайменше 8 символів')
  if (!businessName) return fail(400, 'Вкажіть назву бізнесу')
  const state = emptyState(email, password, String(body.full_name ?? '').trim(), businessName)
  state.signed_in = true
  saveState(state)
  return { status: 200, body: session(state) }
}

// ---------------------------------------------------------------- cabinet

function home(state: DemoState): Result {
  const hasService = state.services.some((s) => s.is_active)
  const hasBooking = state.appointments.length > 0
  const botConnected = Boolean(state.bot.token_last4)
  const steps = [
    {
      key: 'service',
      done: hasService,
      title: 'Додайте першу послугу',
      hint: 'Назва, ціна й тривалість — і клієнти бачать вільні вікна.',
      href: '/app/services',
      cta: 'Додати послугу',
    },
    {
      key: 'booking',
      done: hasBooking,
      title: 'Зробіть тестовий запис',
      hint: 'Відкрийте свою сторінку запису й запишіться як клієнт.',
      href: publicUrl(state),
      cta: 'Відкрити сторінку запису',
      external: true,
    },
    {
      key: 'bot',
      done: botConnected,
      title: 'Підключіть Telegram-бота',
      hint: 'Клієнти записуються в Telegram, а ви отримуєте сповіщення.',
      href: '/app/bot',
      cta: 'Підключити бота',
    },
  ]
  const done = steps.filter((s) => s.done).length
  const now = new Date()
  const tomorrow = new Date(now)
  tomorrow.setDate(now.getDate() + 1)
  const active = upcoming(state)
  return ok({
    ...ctx(state),
    business_name: state.business.name,
    public_url: publicUrl(state),
    public_path: `/b/${state.business.slug}`,
    next_step: steps.find((s) => !s.done) ?? null,
    activation_steps: steps,
    done_steps: done,
    total_steps: steps.length,
    setup_percent: Math.round((done / steps.length) * 100),
    services_count: state.services.length,
    today_appointments_count: active.filter((a) => sameDay(appointmentStart(a), now)).length,
    tomorrow_appointments_count: active.filter((a) => sameDay(appointmentStart(a), tomorrow)).length,
    bot_connected: botConnected,
    has_service: hasService,
    has_schedule: true,
  })
}

function listServices(state: DemoState): Result {
  return ok({
    ...ctx(state),
    services: state.services.map(serviceDto),
    max_services: planOf(state.subscription.plan_code).max_services,
    public_url: publicUrl(state),
  })
}

function createService(state: DemoState, body: Json): Result {
  const name = String(body.name ?? '').trim()
  const price = Number.parseFloat(String(body.price ?? '').replace(',', '.'))
  const minutes = Number(body.duration_minutes)
  if (!name) return fail(400, 'Вкажіть назву послуги')
  if (!Number.isFinite(price) || price < 0) return fail(400, 'Невірна ціна')
  if (!Number.isInteger(minutes) || minutes < 5 || minutes > 1440) {
    return fail(400, 'Тривалість — від 5 до 1440 хвилин')
  }
  const limit = planOf(state.subscription.plan_code).max_services
  if (state.services.length >= limit) {
    return fail(403, `Ліміт тарифу: ${limit} послуг. Оберіть більший тариф у Підписці.`)
  }
  const service: DemoService = {
    id: nextId(state),
    name: name.slice(0, 255),
    description: String(body.description ?? '').slice(0, 2000),
    price: Math.round(price * 100) / 100,
    duration_minutes: minutes,
    is_active: true,
  }
  state.services.push(service)
  saveState(state)
  const list = listServices(state)
  return { ...list, body: { ...list.body, service: serviceDto(service) } }
}

function listAppointments(state: DemoState): Result {
  return ok({
    ...ctx(state),
    public_url: publicUrl(state),
    timezone: state.business.timezone,
    appointments: upcoming(state).map((a) => ({
      id: a.id,
      starts_at: appointmentStart(a).toISOString(),
      ends_at: appointmentEnd(state, a).toISOString(),
      status: a.status,
      status_label: 'Підтверджено',
      service_name: serviceById(state, a.service_id)?.name ?? 'Послуга',
      customer_name: a.customer_name,
      customer_phone: a.customer_phone,
      notes: a.notes,
    })),
  })
}

function botSettings(state: DemoState, message?: string): Result {
  const b = state.bot
  return ok({
    ...ctx(state),
    username: b.username,
    token_masked: b.token_last4 ? `••••••••${b.token_last4}` : '',
    has_bot_token: Boolean(b.token_last4),
    is_active: Boolean(b.token_last4),
    webhook_mode: true,
    owner_telegram_id: b.owner_telegram_id,
    require_channel_sub: b.require_channel_sub,
    required_channel_id: b.required_channel_id,
    required_channel_link: b.required_channel_link,
    can_channel_gate: true,
    can_connect_bot: true,
    public_url: publicUrl(state),
    owner_link: '',
    ...(message ? { message } : {}),
  })
}

function saveBot(state: DemoState, body: Json): Result {
  const token = String(body.token ?? '').trim()
  if (token && !/^\d{5,}:[\w-]{20,}$/.test(token)) {
    return fail(400, 'Схоже, це не токен від BotFather (формат 123456:ABC…)')
  }
  const ownerId = String(body.owner_telegram_id ?? '').trim()
  if (ownerId && !/^\d{4,}$/.test(ownerId)) return fail(400, 'Telegram ID — лише цифри')
  const gate = Boolean(body.require_channel_sub)
  const channelId = String(body.required_channel_id ?? '').trim()
  if (gate && !channelId) return fail(400, 'Вкажіть канал для обовʼязкової підписки')
  state.bot = {
    // Only the last four characters are kept, like the real masked display.
    token_last4: token ? token.slice(-4) : state.bot.token_last4,
    username: String(body.username ?? '').trim().replace(/^@/, ''),
    owner_telegram_id: ownerId,
    require_channel_sub: gate,
    required_channel_id: channelId,
    required_channel_link: String(body.required_channel_link ?? '').trim(),
  }
  saveState(state)
  return botSettings(state, 'Налаштування бота збережено. У демо бот не запускається.')
}

function billing(state: DemoState): Result {
  const sub = state.subscription
  const plan = planOf(sub.plan_code)
  return ok({
    ...ctx(state),
    plan_code: plan.code,
    plan_name: plan.name,
    period: sub.period,
    channel: 'text',
    channel_label: 'Telegram-бот',
    status: sub.status,
    status_label: SUB_STATUS_LABELS[sub.status] ?? sub.status,
    amount_uah: sub.period === 'annual' ? annual(plan.price) : plan.price,
    discount_percent: 0,
    trial_ends_at: sub.status === 'trialing' ? sub.trial_ends_at : null,
    current_period_end: sub.current_period_end,
    wallet_balance_uah: state.wallet_balance_uah,
    payment_instructions: '',
    card_checkout: true,
    plans: PLANS.map((p) => ({
      code: p.code,
      name: p.name,
      price_uah: p.price,
      price_annual_uah: annual(p.price),
      due_month_uah: p.price,
      due_annual_uah: annual(p.price),
      tagline: p.tagline,
    })),
    recent_payments: [...state.payments]
      .reverse()
      .slice(0, 5)
      .map((p) => ({
        id: p.id,
        amount_uah: p.amount_uah,
        status: p.status,
        plan_code: p.plan_code,
        kind: p.kind,
        card_last4: p.card_last4,
        reject_reason: p.reject_reason,
        created_at: p.created_at,
      })),
  })
}

function checkout(state: DemoState, body: Json): Result {
  let payment: DemoPayment
  const base = {
    id: nextId(state),
    order_id: `demo_${Date.now().toString(36)}`,
    status: 'pending' as const,
    card_last4: '',
    reject_reason: '',
    created_at: new Date().toISOString(),
  }
  if (body.kind === 'topup') {
    const amount = Number(body.amount_uah)
    if (!Number.isInteger(amount) || amount < 1 || amount > 50000) {
      return fail(400, 'Сума поповнення — від 1 до 50 000 ₴')
    }
    payment = { ...base, kind: 'topup', plan_code: '', period: 'monthly', amount_uah: amount }
  } else {
    const plan = PLANS.find((p) => p.code === body.plan_code)
    if (!plan || !plan.price) return fail(400, 'Цей тариф не оплачується карткою')
    const period = body.period === 'annual' ? 'annual' : 'monthly'
    const amount = period === 'annual' ? (annual(plan.price) ?? 0) : plan.price
    payment = { ...base, kind: 'subscription', plan_code: plan.code, period, amount_uah: amount }
  }
  state.payments.push(payment)
  saveState(state)
  return ok({ redirect: `${basePath()}pay/${payment.order_id}` })
}

// ---------------------------------------------------------------- hosted payment page

function findOrder(state: DemoState, orderId: string): DemoPayment | undefined {
  return state.payments.find((p) => p.order_id === orderId)
}

function orderDto(state: DemoState, p: DemoPayment): Json {
  const plan = planOf(p.plan_code)
  return {
    order_id: p.order_id,
    kind: p.kind,
    title: p.kind === 'topup' ? 'Поповнення балансу' : `Підписка ${plan.name}`,
    period: p.period,
    amount_uah: p.amount_uah,
    status: p.status,
    card_last4: p.card_last4,
    reject_reason: p.reject_reason,
    business_name: state.business.name,
    test_cards: TEST_CARDS,
  }
}

function payOrder(state: DemoState, orderId: string, body: Json): Result {
  const payment = findOrder(state, orderId)
  if (!payment) return fail(404, 'Замовлення не знайдено')
  if (payment.status !== 'pending') return ok({ order: orderDto(state, payment) })
  const number = String(body.card_number ?? '').replace(/\D/g, '')
  const error = validateCard(number, String(body.card_expiry ?? ''), String(body.card_cvv ?? ''))
  if (error) return { status: 400, body: { ok: false, error, order: orderDto(state, payment) } }
  payment.card_last4 = number.slice(-4)
  const declined = DECLINE_CARDS[number]
  if (declined) {
    payment.status = 'rejected'
    payment.reject_reason = declined
  } else {
    payment.status = 'confirmed'
    if (payment.kind === 'topup') {
      state.wallet_balance_uah += payment.amount_uah
    } else {
      const months = payment.period === 'annual' ? 12 : 1
      const start = new Date(state.subscription.current_period_end ?? Date.now())
      const from = start.getTime() > Date.now() ? start : new Date()
      from.setMonth(from.getMonth() + months)
      state.subscription = {
        ...state.subscription,
        plan_code: payment.plan_code,
        period: payment.period,
        status: 'active',
        current_period_end: from.toISOString(),
      }
    }
  }
  saveState(state)
  return ok({ order: orderDto(state, payment) })
}

// ---------------------------------------------------------------- public booking page

function freeSlots(state: DemoState, service: DemoService, day: Date): string[] {
  const busy = state.appointments
    .filter((a) => a.status === 'confirmed' && sameDay(appointmentStart(a), day))
    .map((a) => [appointmentStart(a).getTime(), appointmentEnd(state, a).getTime()])
  const slots: string[] = []
  const cursor = new Date(day)
  cursor.setHours(OPEN_HOUR, 0, 0, 0)
  const close = new Date(day)
  close.setHours(CLOSE_HOUR, 0, 0, 0)
  const now = Date.now()
  while (cursor.getTime() + service.duration_minutes * 60_000 <= close.getTime()) {
    const start = cursor.getTime()
    const end = start + service.duration_minutes * 60_000
    const clash = busy.some(([b0, b1]) => start < b1 && end > b0)
    if (!clash && start > now) slots.push(cursor.toISOString())
    cursor.setMinutes(cursor.getMinutes() + SLOT_STEP_MIN)
  }
  return slots
}

function publicPage(state: DemoState, slug: string): Result {
  if (slug !== state.business.slug) return fail(404, 'Сторінку не знайдено')
  return ok({
    business_name: state.business.name,
    services: state.services.filter((s) => s.is_active).map(serviceDto),
  })
}

function publicSlots(state: DemoState, slug: string, params: URLSearchParams): Result {
  if (slug !== state.business.slug) return fail(404, 'Сторінку не знайдено')
  const service = serviceById(state, Number(params.get('service')))
  if (!service) return fail(400, 'Оберіть послугу')
  const day = new Date(`${params.get('date') ?? ''}T00:00:00`)
  if (Number.isNaN(day.getTime())) return fail(400, 'Оберіть дату')
  return ok({ slots: freeSlots(state, service, day) })
}

function publicBook(state: DemoState, slug: string, body: Json): Result {
  if (slug !== state.business.slug) return fail(404, 'Сторінку не знайдено')
  const service = serviceById(state, Number(body.service_id))
  if (!service) return fail(400, 'Оберіть послугу')
  const name = String(body.customer_name ?? '').trim()
  const phone = String(body.customer_phone ?? '').replace(/[^\d+]/g, '')
  if (!name) return fail(400, 'Вкажіть імʼя')
  if (!/^\+?\d{10,13}$/.test(phone)) return fail(400, 'Вкажіть телефон у форматі +380…')
  const startsAt = new Date(String(body.starts_at ?? ''))
  const free = freeSlots(state, service, startsAt)
  if (!free.includes(startsAt.toISOString())) return fail(409, 'Цей час уже зайнятий, оберіть інший')
  state.appointments.push({
    id: nextId(state),
    service_id: service.id,
    customer_name: name.slice(0, 120),
    customer_phone: phone,
    notes: '',
    status: 'confirmed',
    starts_at: startsAt.toISOString(),
  })
  saveState(state)
  return ok({ starts_at: startsAt.toISOString(), service_name: service.name })
}

// ---------------------------------------------------------------- router

function route(method: string, url: URL, body: Json): Result {
  const state = loadState()
  const path = url.pathname

  if (path === '/api/auth/me' && method === 'GET') return { status: 200, body: session(state) }
  if (path === '/api/auth/login' && method === 'POST') return login(state, body)
  if (path === '/api/auth/register' && method === 'POST') return register(body)
  if (path === '/api/auth/logout' && method === 'POST') {
    state.signed_in = false
    saveState(state)
    return { status: 200, body: session(state) }
  }

  const pay = path.match(/^\/api\/demo\/pay\/([\w-]+)$/)
  if (pay) {
    const order = findOrder(state, pay[1])
    if (method === 'POST') return payOrder(state, pay[1], body)
    return order ? ok({ order: orderDto(state, order) }) : fail(404, 'Замовлення не знайдено')
  }

  const pub = path.match(/^\/api\/demo\/public\/([\w-]+)(\/slots|\/book)?$/)
  if (pub) {
    if (pub[2] === '/slots') return publicSlots(state, pub[1], url.searchParams)
    if (pub[2] === '/book' && method === 'POST') return publicBook(state, pub[1], body)
    return publicPage(state, pub[1])
  }

  if (path.startsWith('/api/cabinet/') && !state.signed_in) {
    return { status: 401, body: { ok: false, authenticated: false, error: 'Увійдіть у кабінет' } }
  }
  switch (`${method} ${path}`) {
    case 'GET /api/cabinet/home':
      return home(state)
    case 'GET /api/cabinet/services':
      return listServices(state)
    case 'POST /api/cabinet/services':
      return createService(state, body)
    case 'GET /api/cabinet/appointments':
      return listAppointments(state)
    case 'GET /api/cabinet/bot':
      return botSettings(state)
    case 'POST /api/cabinet/bot':
      return saveBot(state, body)
    case 'GET /api/cabinet/billing':
      return billing(state)
    case 'POST /api/cabinet/billing/checkout':
      return checkout(state, body)
    default:
      return fail(404, `Демо не підтримує ${method} ${path}`)
  }
}

/** fetch()-compatible entry point for src/api/auth.ts in demo builds. */
export async function demoFetch(path: string, init?: RequestInit): Promise<Response> {
  const method = (init?.method || 'GET').toUpperCase()
  let body: Json = {}
  if (typeof init?.body === 'string' && init.body) {
    try {
      body = JSON.parse(init.body) as Json
    } catch {
      return new Response(JSON.stringify({ ok: false, error: 'Bad JSON' }), { status: 400 })
    }
  }
  await new Promise((resolve) => setTimeout(resolve, LATENCY_MS))
  const result = route(method, new URL(path, window.location.origin), body)
  return new Response(JSON.stringify(result.body), {
    status: result.status,
    headers: { 'Content-Type': 'application/json' },
  })
}
