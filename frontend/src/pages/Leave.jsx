import { useEffect, useState } from 'react'
import { api, days, fmtDay, fmtRange, isoDate, monthName, options, query, useApi } from '../lib'
import { useMe } from '../session'
import { Actions, Badge, Button, Card, Filters, Labelled, Load, PageHeader, Pages, Select, Table, Tabs, useTab, useUI } from '../ui'
import { BalanceTable } from './Employee'
import { personOptions } from './People'

/** Shared approve / reject dialog for leave and expenses. */
export function decide(ui, { path, decision, text, reload }) {
  const rejecting = decision === 'rejected'
  ui.form({
    title: rejecting ? 'Reject request' : 'Approve request', text, submit: rejecting ? 'Reject' : 'Approve', danger: rejecting,
    done: rejecting ? 'Request rejected' : 'Request approved',
    fields: [{ name: 'note', label: rejecting ? 'Reason' : 'Note', type: 'textarea', rows: 3, required: rejecting, max: 300 }],
    onSubmit: (v) => api.post(path, { ...v, decision }).then(reload),
  })
}

export default function Leave() {
  const me = useMe()
  const ui = useUI()
  const [tab, setTab] = useTab('mine')
  const [version, setVersion] = useState(0)
  const types = useApi('/leave/types')
  const people = useApi(me.isAdmin ? '/employees/options' : null)

  const request = (forOthers) =>
    ui.form({
      title: forOthers ? 'Record leave for an employee' : 'Request leave', submit: forOthers ? 'Save request' : 'Send request', done: 'Request sent',
      fields: [
        ...(forOthers ? [{ name: 'employee_id', label: 'Employee', type: 'select', options: personOptions(people.data), required: true, full: true }] : []),
        { name: 'leave_type_id', label: 'Leave type', type: 'select', required: true, full: true, options: types.data.filter((t) => t.active).map((t) => [t.id, t.name]) },
        { name: 'start_date', label: 'First day', type: 'date', required: true },
        { name: 'end_date', label: 'Last day', type: 'date', required: true, help: (v) => <LeaveLength values={v} /> },
        { name: 'half_day', label: 'Half day only', type: 'checkbox', when: (v) => v.start_date && v.start_date === v.end_date },
        { name: 'reason', label: 'Reason', type: 'textarea', rows: 3, max: 300 },
      ],
      onSubmit: (v) => api.post('/leave/requests', v).then(() => setVersion((n) => n + 1)),
    })

  return (
    <>
      <PageHeader title="Leave">
        {me.isAdmin && people.data && types.data && <Button onClick={() => request(true)}>Record for employee</Button>}
        {types.data && <Button variant="primary" onClick={() => request(false)}>Request leave</Button>}
      </PageHeader>
      <Tabs value={tab} onChange={setTab} tabs={[['mine', 'My leave'], me.hasTeam && ['team', 'Team requests'], ['calendar', 'Calendar']]} />
      {tab === 'calendar' ? <Calendar /> : tab === 'team' && me.hasTeam ? <Requests key={`t${version}`} scope="team" /> : <Mine key={`m${version}`} />}
    </>
  )
}

function LeaveLength({ values: { start_date, end_date, half_day } }) {
  const [text, setText] = useState('')
  useEffect(() => {
    if (!start_date || !end_date) return setText('')
    let current = true
    const half = half_day && start_date === end_date
    api.get(`/leave/preview${query({ start_date, end_date, half_day: half })}`).then(
      (r) => current && setText(`Uses ${days(r.days)}`),
      (e) => current && setText(e.message),
    )
    return () => {
      current = false
    }
  }, [start_date, end_date, half_day])
  return text || 'Weekends and holidays are not counted'
}

function Mine() {
  const me = useMe()
  const [year, setYear] = useState(me.today.slice(0, 4))
  const balances = useApi(`/leave/balances?year=${year}`)
  const current = Number(me.today.slice(0, 4))
  return (
    <div className="space-y-5">
      <Card
        title="Balances" flush
        action={
          <div className="w-28">
            <Select aria-label="Year" options={[current - 1, current, current + 1].map((y) => [y, y])} value={year} onChange={(e) => setYear(e.target.value)} />
          </div>
        }
      >
        <Load from={balances}>{(rows) => <BalanceTable rows={rows} />}</Load>
      </Card>
      <Requests scope="mine" onChange={balances.reload} />
    </div>
  )
}

function Requests({ scope, onChange }) {
  const ui = useUI()
  const team = scope === 'team'
  const [filter, setFilter] = useState({ status: team ? 'pending' : '', page: 1 })
  const list = useApi(`/leave/requests${query({ ...filter, scope })}`)
  const reload = () => {
    list.reload()
    onChange?.()
  }
  const act = (r, decision) =>
    decide(ui, {
      path: `/leave/requests/${r.id}/decision`, decision, reload,
      text: `${r.employee.name}, ${r.type.toLowerCase()}, ${fmtRange(r.start_date, r.end_date)} (${days(r.days)})`,
    })
  const cancel = (r) =>
    ui.form({
      title: 'Cancel this leave?', text: `${r.type}, ${fmtRange(r.start_date, r.end_date)}`, submit: 'Cancel leave', danger: true, done: 'Leave cancelled',
      onSubmit: () => api.post(`/leave/requests/${r.id}/cancel`).then(reload),
    })
  return (
    <>
      <Filters>
        <Labelled text="Status">
          <Select placeholder="All" options={options('pending', 'approved', 'rejected', 'cancelled')} value={filter.status} onChange={(e) => setFilter({ status: e.target.value, page: 1 })} />
        </Labelled>
      </Filters>
      <Load from={list}>
        {(d) => (
          <div className="card">
            <Table
              rows={d.items} empty={filter.status === 'pending' ? 'No requests are waiting' : 'No leave requests'}
              columns={[
                team && ['Employee', (r) => r.employee.name],
                ['Type', (r) => r.type],
                ['Dates', (r) => fmtRange(r.start_date, r.end_date)],
                ['Length', (r) => days(r.days)],
                ['Reason', (r) => r.decision_note ? `${r.reason ? `${r.reason}. ` : ''}Reply: ${r.decision_note}` : r.reason],
                ['Status', (r) => <Badge status={r.status} />],
                ['', (r) => (
                  <Actions>
                    {r.can_decide && <Button small variant="primary" onClick={() => act(r, 'approved')}>Approve</Button>}
                    {r.can_decide && <Button small onClick={() => act(r, 'rejected')}>Reject</Button>}
                    {r.can_cancel && !(team && r.can_decide) && <Button small onClick={() => cancel(r)}>Cancel</Button>}
                  </Actions>
                ), 'right'],
              ]}
            />
            <Pages data={d} onChange={(page) => setFilter((f) => ({ ...f, page }))} />
          </div>
        )}
      </Load>
    </>
  )
}

function Calendar() {
  const me = useMe()
  const [{ year, month }, setMonth] = useState(() => {
    const [y, m] = me.today.split('-').map(Number)
    return { year: y, month: m }
  })
  const data = useApi(`/leave/calendar?year=${year}&month=${month}`)
  const move = (n) => {
    const d = new Date(year, month - 1 + n, 1)
    setMonth({ year: d.getFullYear(), month: d.getMonth() + 1 })
  }
  const first = new Date(year, month - 1, 1)
  const offset = (first.getDay() + 6) % 7
  const total = new Date(year, month, 0).getDate()
  return (
    <Card
      title={monthName(year, month)} flush
      action={
        <div className="flex gap-2">
          <Button small onClick={() => move(-1)}>Previous</Button>
          <Button small onClick={() => move(1)}>Next</Button>
        </div>
      }
    >
      <Load from={data}>
        {(d) => {
          const cells = Array.from({ length: total }, (_, i) => {
            const date = isoDate(new Date(year, month - 1, i + 1))
            const working = d.working_days.includes(date)
            return {
              date, number: i + 1, working,
              holiday: d.holidays.find((h) => h.date === date)?.name,
              away: working ? d.leave.filter((l) => l.start_date <= date && l.end_date >= date) : [],
            }
          })
          const busy = cells.filter((c) => c.holiday || c.away.length)
          return (
            <>
              <div className="hidden md:block">
                <div className="grid grid-cols-7 border-b border-line text-sm text-muted">
                  {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((n) => <div key={n} className="px-2 py-2">{n}</div>)}
                </div>
                <div className="grid grid-cols-7 gap-px overflow-hidden rounded-b-lg bg-line">
                  {Array.from({ length: offset }, (_, i) => <div key={`b${i}`} className="bg-canvas" />)}
                  {cells.map((c) => (
                    <div key={c.date} className={`min-h-24 min-w-0 p-2 text-sm ${c.working ? 'bg-surface' : 'bg-canvas'}`}>
                      <span className={c.date === me.today ? 'rounded bg-accent px-1.5 py-0.5 font-medium text-on-fill' : 'text-muted'}>{c.number}</span>
                      {c.holiday && <p className="mt-1 font-medium">{c.holiday}</p>}
                      {c.away.slice(0, 3).map((l) => (
                        <p key={l.id} className="mt-1 truncate rounded bg-accent-soft px-1.5 py-0.5 text-accent-dark" title={`${l.employee}${l.half_day ? ', half day' : ''}`}>{l.employee}</p>
                      ))}
                      {c.away.length > 3 && <p className="mt-1 text-muted" title={c.away.slice(3).map((l) => l.employee).join(', ')}>and {c.away.length - 3} more</p>}
                    </div>
                  ))}
                  {Array.from({ length: (7 - ((offset + total) % 7)) % 7 }, (_, i) => <div key={`a${i}`} className="bg-canvas" />)}
                </div>
              </div>
              <ul className="divide-y divide-line md:hidden">
                {busy.map((c) => (
                  <li key={c.date} className="flex gap-4 px-4 py-3">
                    <span className="w-24 shrink-0 text-muted">{fmtDay(c.date)}</span>
                    <span>{[c.holiday, ...c.away.map((l) => l.employee)].filter(Boolean).join(', ')}</span>
                  </li>
                ))}
                {!busy.length && <li className="px-4 py-10 text-center text-muted">No one is away this month</li>}
              </ul>
            </>
          )
        }}
      </Load>
    </Card>
  )
}
