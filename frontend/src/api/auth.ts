/** Auth client — httpOnly cookie session only. Never store tokens in JS/localStorage. */

export type MemberRole = 'owner' | 'admin' | 'staff'

export type BusinessSummary = {
  id: number
  name: string
  role: MemberRole | string
  role_label?: string
  is_current?: boolean
  mode?: string
}

export type AuthUser = {
  id: number
  email: string
  full_name: string
}

export type AuthSession = {
  ok: boolean
  authenticated: boolean
  user: AuthUser | null
  business_id: number | null
  role: MemberRole | string | null
  mode: string | null
  businesses: BusinessSummary[]
  csrf_token?: string | null
  error?: string
  redirect?: string
}

/** In-memory CSRF for future /api writes beyond auth. Not a secret in localStorage. */
let csrfToken: string | null = null

export function rememberCsrf(token?: string | null) {
  if (token) csrfToken = token
}

export function getCsrfToken() {
  return csrfToken
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase()
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'Content-Type': 'application/json',
    ...((init?.headers as Record<string, string>) || {}),
  }
  // Attach CSRF on mutating /api calls except auth bootstrap.
  const authExempt =
    path === '/api/auth/login' ||
    path === '/api/auth/register' ||
    path === '/api/auth/logout'
  if (
    csrfToken &&
    !authExempt &&
    path.startsWith('/api/') &&
    ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)
  ) {
    headers['X-CSRF-Token'] = csrfToken
  }

  const request: RequestInit = { credentials: 'include', ...init, headers }
  // VITE_DEMO is replaced at build time, so production bundles drop this branch
  // and never include the mock (see vite.config.ts and the CI bundle check).
  const res =
    import.meta.env.VITE_DEMO === '1'
      ? await (await import('../demo/mockApi')).demoFetch(path, request)
      : await fetch(path, request)
  const data = (await res.json().catch(() => ({}))) as T & {
    error?: string
    csrf_token?: string | null
  }
  if (data && typeof data === 'object' && 'csrf_token' in data) {
    rememberCsrf(data.csrf_token)
  }
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`)
    ;(err as Error & { status?: number; data?: unknown }).status = res.status
    ;(err as Error & { status?: number; data?: unknown }).data = data
    throw err
  }
  return data
}

export function fetchMe() {
  return api<AuthSession>('/api/auth/me')
}

export function login(email: string, password: string) {
  return api<AuthSession>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function register(payload: {
  email: string
  password: string
  full_name?: string
  business_name?: string
  referral_code?: string
}) {
  return api<AuthSession>('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function logout() {
  return api<AuthSession>('/api/auth/logout', { method: 'POST' })
}
