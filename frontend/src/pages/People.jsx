import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, options, query, useApi } from '../lib'
import { useMe } from '../session'
import { Avatar, Button, Filters, Labelled, LinkButton, Load, PageHeader, Pages, Select, Table, TextLink, useUI } from '../ui'

export const EMPLOYMENT = options('full_time', 'part_time', 'contract', 'intern')
export const personOptions = (list) => (list ?? []).map((p) => [p.id, `${p.name}, ${p.job_title}`])
export const nameOptions = (list) => (list ?? []).map((d) => [d.id, d.name])

/** Fields shared by "Add employee" and "Hire candidate". */
export const employeeFields = (departments, people) => [
  { name: 'first_name', label: 'First name', required: true, max: 80 },
  { name: 'last_name', label: 'Last name', required: true, max: 80 },
  { name: 'work_email', label: 'Work email', type: 'email', required: true, full: true, help: 'They sign in with this address' },
  { name: 'job_title', label: 'Job title', required: true, max: 100 },
  { name: 'department_id', label: 'Department', type: 'select', options: nameOptions(departments) },
  { name: 'manager_id', label: 'Manager', type: 'select', options: personOptions(people) },
  { name: 'employment_type', label: 'Employment type', type: 'select', options: EMPLOYMENT, required: true, value: 'full_time' },
  { name: 'hire_date', label: 'Start date', type: 'date', required: true },
  { name: 'probation_end', label: 'Probation ends', type: 'date' },
  { name: 'location', label: 'Location', max: 100 },
  { name: 'monthly_salary', label: 'Monthly salary', type: 'number', min: 0, step: '0.01' },
]

export const showPassword = (ui, r) =>
  ui.show({
    title: `Login for ${r.name}`,
    body: (
      <>
        <p className="mb-4">
          Share these details securely. The password is shown only once, and it must be changed at first sign in.
        </p>
        <dl className="space-y-2 rounded-md bg-canvas p-4">
          <div><dt className="text-sm text-muted">Email</dt><dd className="break-all">{r.work_email}</dd></div>
          <div><dt className="text-sm text-muted">Temporary password</dt><dd className="font-mono break-all select-all">{r.temporary_password}</dd></div>
        </dl>
      </>
    ),
  })

export function People() {
  const me = useMe()
  const ui = useUI()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState({ q: '', department_id: '', employment_type: '', status: 'active', page: 1 })
  const list = useApi(`/employees${query(filter)}`)
  const departments = useApi('/departments')
  const people = useApi(me.isAdmin ? '/employees/options' : null)
  const set = (values) => setFilter((f) => ({ ...f, page: 1, ...values }))

  useEffect(() => {
    const t = setTimeout(() => setFilter((f) => (f.q === search ? f : { ...f, q: search, page: 1 })), 250)
    return () => clearTimeout(t)
  }, [search])

  const add = () =>
    ui.form({
      title: 'Add employee',
      fields: employeeFields(departments.data, people.data),
      submit: 'Add employee',
      onSubmit: async (v) => {
        const made = await api.post('/employees', v)
        navigate(`/people/${made.id}`)
        showPassword(ui, made)
      },
    })

  return (
    <>
      <PageHeader title="Directory">
        {me.isAdmin && <LinkButton href="/api/employees/export">Export CSV</LinkButton>}
        {me.isAdmin && <Button variant="primary" onClick={add}>Add employee</Button>}
      </PageHeader>
      <Filters>
        <Labelled text="Search">
          <input type="search" className="control sm:w-64" placeholder="Name, email or job title" value={search} onChange={(e) => setSearch(e.target.value)} />
        </Labelled>
        <Labelled text="Department">
          <Select placeholder="All departments" options={nameOptions(departments.data)} value={filter.department_id} onChange={(e) => set({ department_id: e.target.value })} />
        </Labelled>
        <Labelled text="Employment type">
          <Select placeholder="All types" options={EMPLOYMENT} value={filter.employment_type} onChange={(e) => set({ employment_type: e.target.value })} />
        </Labelled>
        {me.isAdmin && (
          <Labelled text="Status">
            <Select options={[['active', 'Current'], ['left', 'Former']]} value={filter.status} onChange={(e) => set({ status: e.target.value })} />
          </Labelled>
        )}
      </Filters>
      <Load from={list}>
        {(d) => (
          <div className="card">
            <Table
              rows={d.items}
              empty="No one matches these filters"
              columns={[
                ['Name', (e) => <TextLink to={`/people/${e.id}`}>{e.name}</TextLink>],
                ['Job title', (e) => e.job_title],
                ['Department', (e) => e.department],
                ['Manager', (e) => e.manager?.name],
                ['Location', (e) => e.location],
                ['Work email', (e) => <a className="break-all hover:underline" href={`mailto:${e.work_email}`}>{e.work_email}</a>],
              ]}
            />
            <Pages data={d} onChange={(page) => setFilter((f) => ({ ...f, page }))} />
          </div>
        )}
      </Load>
    </>
  )
}

/** A person and everyone in the same department who reports to them */
function Person({ person: p, team, meId, outside }) {
  const reports = team.filter((x) => x.manager_id === p.id)
  return (
    <li>
      <div className="flex gap-3">
        <div className="flex flex-col items-center">
          <Avatar name={p.name} />
          {reports.length > 0 && <span className="w-px flex-1 bg-chart-rest" />}
        </div>
        <div className="min-w-0 pb-1 leading-snug">
          <TextLink to={`/people/${p.id}`} className="break-words">{p.name}</TextLink>
          {p.id === meId && <span className="text-sm text-muted"> (you)</span>}
          <p className="text-sm break-words text-muted">{p.job_title}</p>
          {outside && <p className="text-sm break-words text-muted">Reports to {outside.name}</p>}
        </div>
      </div>
      {reports.length > 0 && (
        <ul className="org-reports">
          {reports.map((r) => <Person key={r.id} person={r} team={team} meId={meId} />)}
        </ul>
      )}
    </li>
  )
}

/** The people with no manager who lead other departments go on top; everyone else is grouped by department. */
function arrange(list) {
  const people = new Map(list.map((p) => [p.id, p]))
  const top = list.filter(
    (p) => !people.has(p.manager_id) && list.some((x) => x.manager_id === p.id && x.department !== p.department),
  )
  const rest = list.filter((p) => !top.includes(p))
  const departments = [...new Set(rest.map((p) => p.department))].map((name) => {
    const team = rest.filter((p) => p.department === name)
    const ids = new Set(team.map((p) => p.id))
    return { name, team, leads: team.filter((p) => !ids.has(p.manager_id)) }
  })
  // Largest first, so cards in a row have similar heights. People without a department come last
  departments.sort((a, b) => !a.name - !b.name || b.team.length - a.team.length || a.name.localeCompare(b.name))
  // With one person on top, the line already shows who the department heads report to
  const manager = (p) => (top.length === 1 && p.manager_id === top[0].id ? null : people.get(p.manager_id))
  return { top, departments, manager }
}

const headcount = (n) => `${n} ${n === 1 ? 'person' : 'people'}`

export function OrgChart() {
  const me = useMe()
  const chart = useApi('/employees/org-chart')
  return (
    <>
      <PageHeader title="Org chart" text={chart.data && `${headcount(chart.data.length)} at ${me.company.name}`} />
      <Load from={chart}>
        {(list) => {
          const { top, departments, manager } = arrange(list)
          return (
            <>
              {top.length > 0 && (
                <>
                  <ul className="flex flex-wrap justify-center gap-4">
                    {top.map((p) => (
                      <li key={p.id} className="card flex max-w-full items-center gap-3 border-accent px-5 py-4">
                        <Avatar name={p.name} />
                        <div className="min-w-0 leading-snug">
                          <TextLink to={`/people/${p.id}`} className="break-words">{p.name}</TextLink>
                          {p.id === me.id && <span className="text-sm text-muted"> (you)</span>}
                          <p className="text-sm break-words text-muted">{p.job_title}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {departments.length > 0 && (
                    <div aria-hidden="true" className="mb-6 border-b border-chart-rest">
                      <div className="mx-auto h-8 w-px bg-chart-rest" />
                    </div>
                  )}
                </>
              )}
              <ul className="grid items-start gap-5 md:grid-cols-2 xl:grid-cols-3">
                {departments.map((d) => (
                  <li key={d.name} className="min-w-0">
                    <section className="card">
                      <div className="flex items-baseline justify-between gap-3 border-b border-line px-5 py-3">
                        <h2 className="min-w-0 font-semibold break-words">{d.name ?? 'No department'}</h2>
                        <span className="shrink-0 text-sm text-muted">{headcount(d.team.length)}</span>
                      </div>
                      <ul className="space-y-5 p-5">
                        {d.leads.map((p) => (
                          <Person key={p.id} person={p} team={d.team} meId={me.id} outside={manager(p)} />
                        ))}
                      </ul>
                    </section>
                  </li>
                ))}
              </ul>
            </>
          )
        }}
      </Load>
    </>
  )
}
