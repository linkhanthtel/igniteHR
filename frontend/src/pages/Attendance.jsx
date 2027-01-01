import { useState } from 'react'
import { api, fmtDay, isoDate, parseDate, query, useApi } from '../lib'
import { useMe } from '../session'
import { Actions, Badge, Button, Filters, Labelled, LinkButton, Load, PageHeader, Pages, Select, Table, Tabs, TextLink, useTab, useUI } from '../ui'
import { ClockCard } from './Home'
import { personOptions } from './People'

const daysBefore = (date, n) => {
  const d = parseDate(date)
  d.setDate(d.getDate() - n)
  return isoDate(d)
}

export default function Attendance() {
  const me = useMe()
  const [tab, setTab] = useTab('mine')
  return (
    <>
      <PageHeader title="Attendance" />
      {me.hasTeam && (
        <Tabs value={tab} onChange={setTab} tabs={[['mine', 'My time'], ['day', 'Team by day'], ['records', 'Team records']]} />
      )}
      {me.hasTeam && tab === 'day' ? <Day /> : me.hasTeam && tab === 'records' ? <Records key="team" scope="team" /> : <Records key="mine" scope="mine" />}
    </>
  )
}

function Day() {
  const me = useMe()
  const [date, setDate] = useState(me.today)
  const [status, setStatus] = useState('')
  const list = useApi(date ? `/attendance/day?date=${date}` : null)
  return (
    <>
      <Filters>
        <Labelled text="Date"><input type="date" className="control" value={date} max={me.today} onChange={(e) => setDate(e.target.value)} /></Labelled>
        <Labelled text="Status">
          <Select
            placeholder="Everyone" value={status} onChange={(e) => setStatus(e.target.value)}
            options={[['present', 'Present'], ['late', 'Late'], ['on_leave', 'On leave'], ['not_in', 'Not in'], ['day_off', 'Day off']]}
          />
        </Labelled>
      </Filters>
      <div className="card">
        <Load from={list}>
          {(rows) => (
            <Table
              rows={rows.filter((r) => !status || r.status === status)} rowKey={(r) => r.employee.id} empty="No one matches"
              columns={[
                ['Employee', (r) => <TextLink to={`/people/${r.employee.id}`}>{r.employee.name}</TextLink>],
                ['Status', (r) => <Badge status={r.status} />],
                ['First in', (r) => r.clock_in, 'right'],
                ['Last out', (r) => r.clock_out, 'right'],
                ['Hours', (r) => r.hours, 'right'],
              ]}
            />
          )}
        </Load>
      </div>
    </>
  )
}

function Records({ scope }) {
  const me = useMe()
  const ui = useUI()
  const team = scope === 'team'
  const [filter, setFilter] = useState({ start: daysBefore(me.today, 30), end: me.today, employee_id: '', page: 1 })
  const set = (v) => setFilter((f) => ({ ...f, page: 1, ...v }))
  const ready = filter.start && filter.end
  const list = useApi(ready ? `/attendance${query({ ...filter, scope })}` : null)
  const people = useApi(team ? '/employees/options?scope=team' : null)

  const edit = (a) =>
    ui.form({
      title: a ? 'Correct attendance' : 'Add attendance', done: 'Saved',
      initial: a ? { ...a, employee_id: a.employee.id } : { date: me.today },
      fields: [
        { name: 'employee_id', label: 'Employee', type: 'select', required: true, full: true, options: a ? [[a.employee.id, a.employee.name]] : personOptions(people.data) },
        { name: 'date', label: 'Date', type: 'date', required: true, max: me.today, full: true },
        { name: 'clock_in', label: 'Clock in', type: 'time', required: true },
        { name: 'clock_out', label: 'Clock out', type: 'time', help: 'An earlier time than clock in counts as the next day' },
        { name: 'note', label: 'Reason', full: true, max: 200 },
      ],
      onSubmit: (v) => (a ? api.put(`/attendance/${a.id}`, v) : api.post('/attendance', v)).then(list.reload),
    })
  const remove = (a) =>
    ui.form({
      title: 'Delete attendance entry?', text: `${a.employee.name}, ${fmtDay(a.date)}`, submit: 'Delete', danger: true, done: 'Deleted',
      onSubmit: () => api.delete(`/attendance/${a.id}`).then(list.reload),
    })

  return (
    <>
      {!team && <div className="mb-5"><ClockCard onChange={list.reload} /></div>}
      <Filters>
        <Labelled text="From"><input type="date" className="control" value={filter.start} onChange={(e) => set({ start: e.target.value })} /></Labelled>
        <Labelled text="To"><input type="date" className="control" value={filter.end} onChange={(e) => set({ end: e.target.value })} /></Labelled>
        {team && (
          <Labelled text="Employee">
            <Select placeholder="Everyone" options={personOptions(people.data)} value={filter.employee_id} onChange={(e) => set({ employee_id: e.target.value })} />
          </Labelled>
        )}
        {ready && <LinkButton href={`/api/attendance/export${query({ ...filter, page: null, scope })}`}>Export CSV</LinkButton>}
        {team && <Button variant="primary" onClick={() => edit()}>Add entry</Button>}
      </Filters>
      <Load from={list}>
        {(d) => (
          <div className="card">
            <Table
              rows={d.items} empty="No time recorded in this period"
              columns={[
                team && ['Employee', (a) => a.employee.name],
                ['Date', (a) => fmtDay(a.date)],
                ['Clock in', (a) => a.clock_in, 'right'],
                ['Clock out', (a) => a.clock_out ?? (a.missing_clock_out ? <Badge tone="bad">Missing</Badge> : 'Working'), 'right'],
                ['Hours', (a) => a.hours, 'right'],
                ['Note', (a) => [a.edited && 'Corrected', a.note].filter(Boolean).join(': ')],
                team && ['', (a) => (
                  <Actions>
                    <Button small onClick={() => edit(a)}>Edit</Button>
                    <Button small onClick={() => remove(a)}>Delete</Button>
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
