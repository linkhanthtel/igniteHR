import { createContext, useCallback, useContext, useEffect, useId, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, label } from './lib'

// ---------- Buttons and text ----------
const VARIANTS = {
  primary: 'bg-accent text-on-fill border-accent hover:bg-accent-dark',
  secondary: 'bg-surface text-ink border-line hover:bg-canvas',
  danger: 'bg-bad text-on-fill border-bad hover:opacity-90',
}

const buttonClass = (variant, small) =>
  `inline-flex items-center justify-center rounded-md border font-medium whitespace-nowrap transition-colors disabled:opacity-50 ${
    small ? 'min-h-8 px-3 text-sm' : 'min-h-10 px-4'
  } ${VARIANTS[variant]}`

export function Button({ variant = 'secondary', small, className = '', ...props }) {
  return <button type="button" className={`${buttonClass(variant, small)} ${className}`} {...props} />
}

/** A link that looks like a button; `to` for pages, `href` for downloads. */
export function LinkButton({ variant = 'secondary', small, to, ...props }) {
  const className = buttonClass(variant, small)
  return to ? <Link to={to} className={className} {...props} /> : <a className={className} {...props} />
}

export const TextLink = ({ className = '', ...props }) => (
  <Link className={`font-medium text-accent hover:underline ${className}`} {...props} />
)

export const FileLink = ({ file, children }) =>
  file ? (
    <a href={`/api/files/${file.id}`} className="font-medium break-words text-accent hover:underline">
      {children ?? file.name}
    </a>
  ) : null

const TONES = {
  good: 'bg-good-soft text-good',
  warn: 'bg-warn-soft text-warn',
  bad: 'bg-bad-soft text-bad',
  info: 'bg-accent-soft text-accent-dark',
  plain: 'bg-canvas text-muted',
}
const STATUS_TONE = {
  approved: 'good', paid: 'good', present: 'good', active: 'good', open: 'good', hired: 'good', done: 'good',
  pending: 'warn', late: 'warn', draft: 'warn', on_hold: 'warn', overdue: 'bad',
  rejected: 'bad', on_leave: 'info', finalized: 'info', offer: 'info', interview: 'info',
}
export function Badge({ status, tone, children }) {
  return (
    <span
      className={`inline-block rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap ${
        TONES[tone ?? STATUS_TONE[status] ?? 'plain']
      }`}
    >
      {children ?? label(status)}
    </span>
  )
}

// ---------- Theme ----------
/** Follows the device until someone picks a theme. The first value is set in index.html. */
export function ThemeToggle() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  useEffect(() => {
    const device = matchMedia('(prefers-color-scheme: dark)')
    const follow = (e) => {
      if (!savedTheme()) setTheme(e.matches ? 'dark' : 'light')
    }
    device.addEventListener('change', follow)
    return () => device.removeEventListener('change', follow)
  }, [])
  const next = theme === 'dark' ? 'light' : 'dark'
  const change = () => {
    setTheme(next)
    try {
      localStorage.setItem('theme', next)
    } catch {
      // Storage is blocked: the choice lasts until the page is closed
    }
  }
  return (
    <button
      type="button" aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`} onClick={change}
      className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-muted transition-colors hover:bg-canvas hover:text-ink"
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {theme === 'dark' ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
          </>
        ) : (
          <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" />
        )}
      </svg>
    </button>
  )
}

function savedTheme() {
  try {
    return localStorage.getItem('theme')
  } catch {
    return null
  }
}

// ---------- Page structure ----------
export function PageHeader({ title, text, back, children }) {
  useEffect(() => {
    document.title = `${title} - igniteHR`
  }, [title])
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        {back && (
          <Link to={back.to} className="no-print mb-1 inline-block text-sm text-muted hover:text-ink hover:underline">
            Back to {back.label}
          </Link>
        )}
        <h1 className="text-2xl font-semibold tracking-tight text-balance">{title}</h1>
        {text && <p className="mt-1 max-w-prose text-muted">{text}</p>}
      </div>
      {children && <div className="no-print flex flex-wrap gap-2">{children}</div>}
    </header>
  )
}

export function Card({ title, action, children, className = '', flush }) {
  return (
    <section className={`card ${className}`}>
      {title && (
        <div className="flex min-h-13 flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2">
          <h2 className="font-semibold">{title}</h2>
          {action}
        </div>
      )}
      <div className={flush ? '' : 'p-4'}>{children}</div>
    </section>
  )
}

export function Empty({ children }) {
  return <p className="px-4 py-10 text-center text-muted">{children}</p>
}

/** Shows loading and error states until data arrives. */
export function Load({ from, children }) {
  if (from.error) {
    return (
      <div className="card p-6">
        <p className="mb-3">{from.error}</p>
        <Button onClick={from.reload}>Try again</Button>
      </div>
    )
  }
  if (!from.data) return <p className="py-10 text-center text-muted">Loading</p>
  return children(from.data)
}

/** Tabs kept in the URL, so links and the back button work. */
export function useTab(fallback) {
  const [params, setParams] = useSearchParams()
  return [params.get('tab') ?? fallback, (tab) => setParams({ tab }, { replace: true })]
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <nav className="no-print mb-5 flex gap-5 overflow-x-auto border-b border-line" aria-label="Sections">
      {tabs.filter(Boolean).map(([key, text]) => (
        <button
          key={key}
          type="button"
          aria-current={value === key ? 'page' : undefined}
          onClick={() => onChange(key)}
          className={`-mb-px border-b-2 py-2.5 font-medium whitespace-nowrap -outline-offset-2 ${
            value === key ? 'border-accent text-accent' : 'border-transparent text-muted hover:text-ink'
          }`}
        >
          {text}
        </button>
      ))}
    </nav>
  )
}

export function Filters({ children }) {
  return <div className="no-print mb-4 flex flex-wrap items-end gap-3 *:w-full sm:*:w-auto">{children}</div>
}

// ---------- Data display ----------
/** A person's initials in a circle */
export function Avatar({ name }) {
  const words = name.split(' ')
  const initials = words[0][0] + (words.length > 1 ? words.at(-1)[0] : '')
  return (
    <span
      aria-hidden="true"
      className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-accent-soft text-sm font-semibold text-accent-dark uppercase"
    >
      {initials}
    </span>
  )
}

/** columns: [heading, render(row), 'right' | undefined] */
export function Table({ columns, rows, empty = 'Nothing here yet', rowKey = (r) => r.id }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  const cols = columns.filter(Boolean)
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            {cols.map(([head, , align], i) => (
              <th key={i} className={align === 'right' ? 'md:text-right' : ''}>
                {head || <span className="sr-only">Actions</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {cols.map(([head, render, align], i) => (
                <td key={i} data-label={head} className={align === 'right' ? 'tabular-nums md:text-right' : ''}>
                  {render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const Actions = ({ children }) => (
  <div className="flex flex-wrap justify-end gap-2">{children}</div>
)

export function Pages({ data, onChange }) {
  const last = Math.max(1, Math.ceil(data.total / data.size))
  if (last === 1) return null
  return (
    <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-3 text-sm text-muted">
      <span>
        Page {data.page} of {last}, {data.total} in total
      </span>
      <div className="flex gap-2">
        <Button small disabled={data.page <= 1} onClick={() => onChange(data.page - 1)}>Previous</Button>
        <Button small disabled={data.page >= last} onClick={() => onChange(data.page + 1)}>Next</Button>
      </div>
    </div>
  )
}

export function Details({ items }) {
  return (
    <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
      {items.filter(Boolean).map(([term, value]) => (
        <div key={term} className="min-w-0">
          <dt className="text-sm text-muted">{term}</dt>
          <dd className="break-words">{value || <span className="text-muted">Not set</span>}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Stat({ label: text, value, to }) {
  const body = (
    <>
      <div className="text-2xl font-semibold tracking-tight">{value}</div>
      <div className="text-sm text-muted">{text}</div>
    </>
  )
  return to ? (
    <Link to={to} className="card block px-4 py-3.5 hover:border-accent">{body}</Link>
  ) : (
    <div className="card px-4 py-3.5">{body}</div>
  )
}

/** Horizontal bars in one colour, each labelled with its own value. */
export function Bars({ rows, format = (v) => v, empty = 'No data for this period' }) {
  const max = Math.max(...rows.map((r) => Number(r.value)), 0)
  if (!max) return <p className="py-6 text-center text-muted">{empty}</p>
  return (
    <ul className="space-y-1">
      {rows.map((r) => (
        <li
          key={r.label}
          className="grid grid-cols-[minmax(4rem,9rem)_1fr_auto] items-center gap-3 rounded px-1 py-1 hover:bg-canvas"
        >
          <span className="truncate text-sm" title={label(r.label)}>{label(r.label)}</span>
          <span className="h-3">
            {Number(r.value) > 0 && (
              <span
                className="block h-full min-w-0.5 rounded-r-[4px] bg-accent"
                style={{ width: `${(r.value / max) * 100}%` }}
              />
            )}
          </span>
          <span className="text-sm tabular-nums">{format(r.value)}</span>
        </li>
      ))}
    </ul>
  )
}

export function Progress({ value }) {
  return (
    <div className="flex items-center gap-3">
      <div
        className="h-2 w-28 overflow-hidden rounded bg-line"
        role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} aria-label="Progress"
      >
        <div className="h-full bg-accent" style={{ width: `${value}%` }} />
      </div>
      <span className="text-sm tabular-nums">{value}%</span>
    </div>
  )
}

// ---------- Forms ----------
export function Labelled({ text, children, className = '' }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-sm font-medium">{text}</span>
      {children}
    </label>
  )
}

export function Select({ options: opts, placeholder, ...props }) {
  return (
    <select className="control" {...props}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {opts.map(([value, text]) => (
        <option key={value} value={value}>{text}</option>
      ))}
    </select>
  )
}

function Input({ field, value, onChange, id, describedBy }) {
  const shared = { id, required: field.required, 'aria-describedby': describedBy }
  const text = { ...shared, value: value ?? '', onChange: (e) => onChange(e.target.value) }
  switch (field.type) {
    case 'select':
      return <Select {...text} options={field.options} placeholder={field.placeholder ?? 'Choose'} />
    case 'textarea':
      return <textarea {...text} rows={field.rows ?? 4} maxLength={field.max ?? 10000} className="control" />
    case 'file':
      return (
        <input
          {...shared}
          type="file"
          className="control"
          accept=".pdf,.png,.jpg,.jpeg,.doc,.docx,.xls,.xlsx,.csv,.txt"
          onChange={(e) => onChange(e.target.files[0] ?? null)}
        />
      )
    default:
      return (
        <input
          {...text}
          type={field.type ?? 'text'}
          min={field.min}
          max={field.type === 'number' || field.type === 'date' ? field.max : undefined}
          maxLength={field.max}
          step={field.step}
          autoComplete={field.autoComplete ?? 'off'}
          className="control"
        />
      )
  }
}

const isVisible = (field, values) => !field.when || field.when(values)

/**
 * Form built from a list of fields:
 * { name, label, type, required, options, help, full, when(values) }
 * Empty inputs are sent as null. Files are uploaded first and sent as an id.
 */
export function Form({ fields = [], initial = {}, submit = 'Save', danger, onSubmit, onCancel, note }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries(fields.map((f) => [f.name, initial[f.name] ?? f.value ?? (f.type === 'checkbox' ? false : '')])),
  )
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const base = useId()
  const set = (name, value) => setValues((v) => ({ ...v, [name]: value }))

  async function handle(e) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const body = {}
      for (const f of fields) {
        if (!isVisible(f, values)) continue
        const v = values[f.name]
        if (f.type === 'file') body[f.name] = v ? (await api.upload(v)).id : null
        else body[f.name] = v === '' ? null : v
      }
      await onSubmit(body)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={handle}>
      <div className="grid gap-4 sm:grid-cols-2">
        {fields.filter((f) => isVisible(f, values)).map((f) => {
          const id = `${base}-${f.name}`
          const help = typeof f.help === 'function' ? f.help(values) : f.help
          const wide = f.full || ['textarea', 'checkbox', 'file', 'days'].includes(f.type)
          if (f.type === 'checkbox') {
            return (
              <label key={f.name} className="flex items-start gap-2.5 sm:col-span-2">
                <input
                  type="checkbox" className="mt-0.5 size-4.5 accent-accent" checked={values[f.name]}
                  onChange={(e) => set(f.name, e.target.checked)}
                />
                <span>{f.label}</span>
              </label>
            )
          }
          if (f.type === 'days') {
            return (
              <fieldset key={f.name} className="sm:col-span-2">
                <legend className="mb-1 text-sm font-medium">{f.label}</legend>
                <div className="flex flex-wrap gap-x-5 gap-y-2">
                  {f.options.map(([value, text]) => (
                    <label key={value} className="flex items-center gap-2">
                      <input
                        type="checkbox" className="size-4.5 accent-accent" checked={values[f.name].includes(value)}
                        onChange={(e) =>
                          set(f.name, e.target.checked
                            ? [...values[f.name], value]
                            : values[f.name].filter((x) => x !== value))
                        }
                      />
                      {text}
                    </label>
                  ))}
                </div>
              </fieldset>
            )
          }
          return (
            <div key={f.name} className={wide ? 'sm:col-span-2' : ''}>
              <label htmlFor={id} className="mb-1 block text-sm font-medium">
                {f.label}
                {!f.required && <span className="font-normal text-muted"> (optional)</span>}
              </label>
              <Input
                field={f} id={id} value={values[f.name]} onChange={(v) => set(f.name, v)}
                describedBy={help ? `${id}-help` : undefined}
              />
              {help && <p id={`${id}-help`} className="mt-1 text-sm text-muted">{help}</p>}
            </div>
          )
        })}
      </div>
      {note}
      {error && (
        <p role="alert" className="mt-4 rounded-md bg-bad-soft px-3 py-2 text-bad">{error}</p>
      )}
      <div className="mt-6 flex flex-wrap justify-end gap-2">
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={busy}>{submit}</Button>
      </div>
    </form>
  )
}

// ---------- Dialogs and messages ----------
const UIContext = createContext(null)
/** toast(text), form({ title, text, fields, onSubmit, done }), show({ title, body }), act(promiseFn, doneText) */
export const useUI = () => useContext(UIContext)

function Dialog({ title, onClose, children }) {
  const ref = useRef(null)
  const id = useId()
  useEffect(() => {
    const el = ref.current
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      className="m-auto w-[min(38rem,calc(100vw-1.5rem))] rounded-lg border border-line bg-surface p-5 text-ink shadow-xl sm:p-6"
    >
      <h2 id={id} className="mb-4 text-lg font-semibold">{title}</h2>
      {children}
    </dialog>
  )
}

export function UIProvider({ children }) {
  const [dialog, setDialog] = useState(null)
  const [message, setMessage] = useState(null)
  const toast = useCallback((text, bad) => setMessage({ text, bad, key: Date.now() }), [])
  useEffect(() => {
    if (!message) return
    const t = setTimeout(() => setMessage(null), message.bad ? 8000 : 4000)
    return () => clearTimeout(t)
  }, [message])
  const close = useCallback(() => setDialog(null), [])
  const act = useCallback(
    async (fn, done) => {
      try {
        const result = await fn()
        if (done) toast(done)
        return result
      } catch (e) {
        toast(e.message, true)
      }
    },
    [toast],
  )
  const [ui] = useState(() => ({
    toast,
    act,
    form: (d) => setDialog({ ...d, kind: 'form', id: Date.now() }),
    show: (d) => setDialog({ ...d, kind: 'show', id: Date.now() }),
  }))

  return (
    <UIContext value={ui}>
      {children}
      {dialog && (
        <Dialog key={dialog.id} title={dialog.title} onClose={close}>
          {dialog.text && <p className="mb-4 text-muted">{dialog.text}</p>}
          {dialog.kind === 'form' ? (
            <Form
              {...dialog}
              onCancel={close}
              onSubmit={async (values) => {
                await dialog.onSubmit(values)
                // Keep the dialog if the handler opened a new one
                setDialog((d) => (d?.id === dialog.id ? null : d))
                if (dialog.done) toast(dialog.done)
              }}
            />
          ) : (
            <>
              {dialog.body}
              <div className="mt-6 flex justify-end">
                <Button variant="primary" onClick={close}>Close</Button>
              </div>
            </>
          )}
        </Dialog>
      )}
      <div role="status" className="no-print fixed inset-x-4 bottom-4 z-50 flex justify-center">
        {message && (
          <div
            className={`flex max-w-lg items-center gap-4 rounded-md px-4 py-3 text-on-fill shadow-lg ${
              message.bad ? 'bg-bad' : 'bg-ink'
            }`}
          >
            <span>{message.text}</span>
            <button type="button" className="text-sm underline" onClick={() => setMessage(null)}>Dismiss</button>
          </div>
        )}
      </div>
    </UIContext>
  )
}
