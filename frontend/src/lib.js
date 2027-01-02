import { useCallback, useEffect, useState } from 'react'

// ---------- API ----------
function errorText(body, status) {
  if (typeof body?.detail === 'string') return body.detail
  if (Array.isArray(body?.detail)) {
    return body.detail
      .map((d) => {
        const field = d.loc?.at(-1)
        const message = d.msg.replace(/^Value error, /, '')
        return typeof field === 'string' ? `${label(field)}: ${message}` : message
      })
      .join('. ')
  }
  return status >= 500 ? 'The server had a problem. Try again in a moment' : 'Something went wrong'
}

async function request(method, path, body) {
  const isForm = body instanceof FormData
  let res
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
      body: isForm ? body : body && JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the server. Check your connection')
  }
  // A 204 reply has no body, even though the server labels it as JSON
  const data = res.status !== 204 && res.headers.get('content-type')?.includes('json') ? await res.json() : null
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'))
    throw new Error(errorText(data, res.status))
  }
  return data
}

export const api = {
  get: (path) => request('GET', path),
  post: (path, body) => request('POST', path, body),
  put: (path, body) => request('PUT', path, body),
  patch: (path, body) => request('PATCH', path, body),
  delete: (path) => request('DELETE', path),
  upload: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('POST', '/files', form)
  },
}

/** Load data for a page. Pass null to skip. Old data stays visible while reloading. */
export function useApi(path) {
  const [state, setState] = useState({ path: null, data: null, error: null })
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (!path) return
    let current = true
    api.get(path).then(
      (data) => current && setState({ path, data, error: null }),
      (e) => current && setState({ path, data: null, error: e.message }),
    )
    return () => {
      current = false
    }
  }, [path, version])
  const reload = useCallback(() => setVersion((v) => v + 1), [])
  return { data: state.data, error: state.error, stale: state.path !== path, reload }
}

export function query(params) {
  const entries = Object.entries(params).filter(([, v]) => v !== '' && v != null && v !== false)
  return entries.length ? `?${new URLSearchParams(entries)}` : ''
}

// ---------- Formatting ----------
let locale = { currency: 'USD', timezone: 'UTC' }
export const setLocale = (company) => {
  locale = company
}

const LABELS = { hr: 'HR', not_in: 'Not in', id: 'ID', tax_id: 'Tax ID', employee_id: 'Employee' }
/** full_time -> Full time */
export const label = (key) =>
  LABELS[key] ?? (key ? key[0].toUpperCase() + key.slice(1).replaceAll('_', ' ') : '')

export const options = (...keys) => keys.map((k) => [k, label(k)])

export const parseDate = (s) => {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y, m - 1, d)
}
export const isoDate = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

export const fmtDate = (s, opts = { day: 'numeric', month: 'short', year: 'numeric' }) =>
  s ? parseDate(s).toLocaleDateString('en-GB', opts) : ''
export const fmtDay = (s) => fmtDate(s, { weekday: 'short', day: 'numeric', month: 'short' })
export const fmtRange = (a, b) =>
  a === b ? fmtDate(a) : `${fmtDate(a, { day: 'numeric', month: 'short' })} to ${fmtDate(b)}`
export const fmtDateTime = (s) =>
  s
    ? new Date(s).toLocaleString('en-GB', {
        day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
        timeZone: locale.timezone,
      })
    : ''
/** "5 minutes ago" for the last week, then the date */
export function timeAgo(s) {
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(s)) / 60_000))
  if (minutes < 1) return 'Just now'
  const ago = new Intl.RelativeTimeFormat('en-GB')
  if (minutes < 60) return ago.format(-minutes, 'minute')
  if (minutes < 24 * 60) return ago.format(-Math.floor(minutes / 60), 'hour')
  if (minutes < 7 * 24 * 60) return ago.format(-Math.floor(minutes / (24 * 60)), 'day')
  return fmtDate(localDay(s))
}
/** The day something happened in the company's timezone, as YYYY-MM-DD */
export const localDay = (s) => new Date(s).toLocaleDateString('en-CA', { timeZone: locale.timezone })
export const monthName = (year, month) =>
  new Date(year, month - 1, 1).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })
export const money = (n) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: locale.currency }).format(n ?? 0)
/** Short amounts for chart axes, such as $12K */
export const moneyShort = (n) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: locale.currency, notation: 'compact', maximumFractionDigits: 1 }).format(n)
export const shortMonth = (year, month) =>
  new Date(year, month - 1, 1).toLocaleDateString('en-GB', { month: 'short' })
export const days = (n) => `${n} ${Number(n) === 1 ? 'day' : 'days'}`

export const MONTHS = Array.from({ length: 12 }, (_, i) => [
  i + 1,
  new Date(2000, i, 1).toLocaleDateString('en-GB', { month: 'long' }),
])
export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
