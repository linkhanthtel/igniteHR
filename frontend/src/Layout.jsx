import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { api, useApi } from './lib'
import { useMe, useSession } from './session'
import { Button, ThemeToggle } from './ui'

const sections = (me) => [
  [null, [['/', 'Home'], ['/tasks', 'Tasks'], ['/announcements', 'Announcements']]],
  ['People', [['/people', 'Directory'], ['/org-chart', 'Org chart'], me.isAdmin && ['/recruitment', 'Recruitment'], ['/interviews', 'My interviews']]],
  ['Time', [['/attendance', 'Attendance'], ['/leave', 'Leave']]],
  ['Pay', [me.isAdmin && ['/payroll', 'Payroll'], ['/payslips', 'My payslips'], ['/expenses', 'Expenses']]],
  ['Company', [['/performance', 'Performance'], ['/documents', 'Documents'], me.isAdmin && ['/reports', 'Reports'], me.isAdmin && ['/settings', 'Settings']]],
]

const linkClass = ({ isActive }) =>
  `block rounded-md px-3 py-2 lg:py-1 ${
    isActive ? 'bg-accent-soft font-medium text-accent-dark' : 'text-ink hover:bg-canvas'
  }`

export default function Layout() {
  const me = useMe()
  const { setMe } = useSession()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const inbox = useApi('/notifications')
  const { reload } = inbox

  useEffect(() => {
    setOpen(false)
    window.scrollTo(0, 0)
    reload()
  }, [pathname, reload])
  useEffect(() => {
    const t = setInterval(reload, 60_000)
    window.addEventListener('notifications-read', reload)
    return () => {
      clearInterval(t)
      window.removeEventListener('notifications-read', reload)
    }
  }, [reload])

  const unread = inbox.data?.unread
  const signOut = () => api.post('/auth/logout').finally(() => setMe(null))

  return (
    <div className="flex min-h-dvh flex-col lg:grid lg:grid-cols-[15rem_1fr] print:block">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-surface focus:p-3">
        Skip to content
      </a>
      <aside className="no-print sticky top-0 z-20 border-b border-line bg-surface lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex items-center justify-between gap-3 px-4 py-3 lg:px-6 lg:pt-5">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <NavLink to="/" className="text-lg leading-tight font-semibold tracking-tight">igniteHR</NavLink>
              <ThemeToggle />
            </div>
            <p className="truncate text-sm text-muted">{me.company.name}</p>
          </div>
          <Button small className="lg:hidden" aria-expanded={open} aria-controls="menu" onClick={() => setOpen(!open)}>
            {open ? 'Close' : unread ? `Menu (${unread})` : 'Menu'}
          </Button>
        </div>
        <div
          id="menu"
          className={`${open ? 'flex' : 'hidden'} max-h-[calc(100dvh-4.25rem)] flex-col overflow-y-auto lg:flex lg:max-h-none lg:min-h-0 lg:flex-1 lg:overflow-hidden`}
        >
          <nav aria-label="Main" className="flex-1 space-y-3 px-3 py-2 lg:min-h-0 lg:overflow-y-auto">
            {sections(me).map(([title, links]) => (
              <div key={title ?? 'main'}>
                {title && <p className="px-3 pb-1 text-sm text-muted">{title}</p>}
                {links.filter(Boolean).map(([to, text]) => (
                  <NavLink key={to} to={to} end={to === '/'} className={linkClass}>{text}</NavLink>
                ))}
              </div>
            ))}
          </nav>
          <div className="border-t border-line px-3 py-3">
            <NavLink to="/notifications" className={linkClass}>
              Notifications{unread ? ` (${unread})` : ''}
            </NavLink>
            <NavLink to={`/people/${me.id}`} className={linkClass}>My profile</NavLink>
            <NavLink to="/account" className={linkClass}>Change password</NavLink>
            <button type="button" onClick={signOut} className="w-full rounded-md px-3 py-2 text-left lg:py-1 hover:bg-canvas">
              Sign out
            </button>
          </div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col px-4 sm:px-6 lg:px-10">
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 py-6 lg:py-8">
          <Outlet key={pathname} />
        </main>
        <footer className="no-print mx-auto flex w-full max-w-6xl flex-wrap justify-between gap-x-4 gap-y-1 border-t border-line py-4 text-sm text-muted">
          <span>© {me.today.slice(0, 4)} {me.company.name}</span>
          <span>Powered by igniteHR</span>
        </footer>
      </div>
    </div>
  )
}
