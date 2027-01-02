import { useEffect } from 'react'
import { api } from '../lib'
import { Form, ThemeToggle } from '../ui'

const TIMEZONES = Intl.supportedValuesOf('timeZone')
const CURRENCIES = Intl.supportedValuesOf('currency')
export const timezoneOptions = ['UTC', ...TIMEZONES.filter((t) => t !== 'UTC')].map((t) => [t, t.replaceAll('_', ' ')])
export const currencyOptions = CURRENCIES.map((c) => [c, c])

export const passwordField = (name, label) => ({
  name, label, type: 'password', required: true, full: true, autoComplete: 'new-password', max: 72,
  help: 'At least 10 characters',
})

function Shell({ title, text, wide, children }) {
  useEffect(() => {
    document.title = `${title} - igniteHR`
  }, [title])
  return (
    <main className={`mx-auto px-4 py-12 sm:py-20 ${wide ? 'max-w-xl' : 'max-w-md'}`}>
      <div className="mb-6 flex items-center gap-1.5">
        <p className="text-lg font-semibold tracking-tight">igniteHR</p>
        <ThemeToggle />
      </div>
      <div className="card p-6">
        <h1 className="text-xl font-semibold">{title}</h1>
        <p className="mt-1 mb-6 text-muted">{text}</p>
        {children}
      </div>
    </main>
  )
}

export function Login({ onDone }) {
  return (
    <Shell title="Sign in" text="Use your work email. HR can reset your password if you have forgotten it.">
      <Form
        fields={[
          { name: 'email', label: 'Work email', type: 'email', required: true, full: true, autoComplete: 'username' },
          { name: 'password', label: 'Password', type: 'password', required: true, full: true, autoComplete: 'current-password' },
        ]}
        submit="Sign in"
        onSubmit={async (v) => onDone(await api.post('/auth/login', v))}
      />
    </Shell>
  )
}

export function Setup({ onDone }) {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
  return (
    <Shell wide title="Set up your company" text="This creates the first HR admin account. You can change company details later in Settings.">
      <Form
        fields={[
          { name: 'company_name', label: 'Company name', required: true, full: true, max: 100 },
          { name: 'currency', label: 'Currency', type: 'select', options: currencyOptions, required: true },
          { name: 'timezone', label: 'Timezone', type: 'select', options: timezoneOptions, required: true },
          { name: 'first_name', label: 'Your first name', required: true, max: 80 },
          { name: 'last_name', label: 'Your last name', required: true, max: 80 },
          { name: 'email', label: 'Work email', type: 'email', required: true, full: true, autoComplete: 'username' },
          passwordField('password', 'Password'),
        ]}
        initial={{ currency: 'USD', timezone: timezoneOptions.some(([t]) => t === zone) ? zone : 'UTC' }}
        submit="Create company"
        onSubmit={async (v) => onDone(await api.post('/auth/setup', v))}
      />
    </Shell>
  )
}

export function NewPassword({ onDone, onSignOut }) {
  return (
    <Shell title="Choose a new password" text="You signed in with a temporary password. Choose your own to continue.">
      <Form
        fields={[
          { name: 'current_password', label: 'Temporary password', type: 'password', required: true, full: true, autoComplete: 'current-password' },
          passwordField('new_password', 'New password'),
        ]}
        submit="Save and continue"
        onSubmit={async (v) => onDone(await api.post('/auth/password', v))}
      />
      <button
        type="button" className="mt-4 text-sm text-muted underline"
        onClick={() => api.post('/auth/logout').finally(onSignOut)}
      >
        Sign out
      </button>
    </Shell>
  )
}
