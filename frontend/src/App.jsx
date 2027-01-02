import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api, setLocale } from './lib'
import Layout from './Layout'
import { SessionContext } from './session'
import { Button } from './ui'
import Announcements from './pages/Announcements'
import Attendance from './pages/Attendance'
import { Login, NewPassword, Setup } from './pages/Auth'
import { Account, Documents, Notifications, Tasks } from './pages/Company'
import Employee from './pages/Employee'
import Expenses from './pages/Expenses'
import Home from './pages/Home'
import Leave from './pages/Leave'
import { OrgChart, People } from './pages/People'
import { Payroll, PayrollRun, Payslip, Payslips } from './pages/Payroll'
import Performance from './pages/Performance'
import { Candidate, Interviews, Job, Jobs } from './pages/Recruitment'
import Reports from './pages/Reports'
import Settings from './pages/Settings'

export default function App() {
  // state: loading | offline | setup | login | ready
  const [state, setState] = useState('loading')
  const [me, setUser] = useState(null)

  const setMe = (user) => {
    if (user) setLocale(user.company)
    setUser(user)
    setState(user ? 'ready' : 'login')
  }

  async function start() {
    try {
      const { needs_setup } = await api.get('/auth/status')
      if (needs_setup) return setState('setup')
    } catch {
      return setState('offline')
    }
    api.get('/auth/me').then(setMe, () => setMe(null))
  }

  useEffect(() => {
    start()
    const signedOut = () => setMe(null)
    window.addEventListener('signed-out', signedOut)
    return () => window.removeEventListener('signed-out', signedOut)
  }, [])

  if (state === 'loading') return null
  if (state === 'offline') {
    return (
      <div className="mx-auto max-w-sm px-4 py-24 text-center">
        <p className="mb-4">The server is not responding.</p>
        <Button onClick={start}>Try again</Button>
      </div>
    )
  }
  if (state === 'setup') return <Setup onDone={setMe} />
  if (state === 'login') return <Login onDone={setMe} />
  if (me.must_change_password) return <NewPassword onDone={setMe} onSignOut={() => setMe(null)} />

  const admin = (page) => (me.role === 'admin' ? page : <Navigate to="/" replace />)
  return (
    <SessionContext value={{ me, setMe }}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="tasks" element={<Tasks />} />
          <Route path="announcements" element={<Announcements />} />
          <Route path="people" element={<People />} />
          <Route path="people/:id" element={<Employee />} />
          <Route path="org-chart" element={<OrgChart />} />
          <Route path="attendance" element={<Attendance />} />
          <Route path="leave" element={<Leave />} />
          <Route path="payslips" element={<Payslips />} />
          <Route path="payslips/:id" element={<Payslip />} />
          <Route path="expenses" element={<Expenses />} />
          <Route path="performance" element={<Performance />} />
          <Route path="interviews" element={<Interviews />} />
          <Route path="documents" element={<Documents />} />
          <Route path="notifications" element={<Notifications />} />
          <Route path="account" element={<Account />} />
          <Route path="payroll" element={admin(<Payroll />)} />
          <Route path="payroll/:id" element={admin(<PayrollRun />)} />
          <Route path="recruitment" element={admin(<Jobs />)} />
          <Route path="recruitment/:id" element={admin(<Job />)} />
          <Route path="recruitment/candidates/:id" element={admin(<Candidate />)} />
          <Route path="reports" element={admin(<Reports />)} />
          <Route path="settings" element={admin(<Settings />)} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </SessionContext>
  )
}
