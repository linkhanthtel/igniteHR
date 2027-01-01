import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, options, query, useApi } from '../lib'
import { useMe } from '../session'
import { Button, Empty, Filters, Labelled, LinkButton, Load, PageHeader, Pages, Select, Table, TextLink, useUI } from '../ui'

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

function Branch({ person, children, open }) {
  const reports = children.get(person.id) ?? []
  const line = (
    <span className="flex flex-wrap items-baseline gap-x-3">
      <TextLink to={`/people/${person.id}`}>{person.name}</TextLink>
      <span className="text-muted">{person.job_title}</span>
    </span>
  )
  if (!reports.length) return <li className="py-1.5">{line}</li>
  return (
    <li className="py-1.5">
      <details open={open} className="group">
        <summary className="flex flex-wrap items-baseline gap-x-3">
          {line}
          <span className="text-sm text-muted underline">
            <span className="group-open:hidden">Show</span>
            <span className="hidden group-open:inline">Hide</span> {reports.length}{' '}
            {reports.length === 1 ? 'report' : 'reports'}
          </span>
        </summary>
        <ul className="mt-1 ml-1 border-l border-line pl-4 sm:pl-6">
          {reports.map((r) => <Branch key={r.id} person={r} open>{children}</Branch>)}
        </ul>
      </details>
    </li>
  )
}

export function OrgChart() {
  const chart = useApi('/employees/org-chart')
  const children = useMemo(() => {
    const list = chart.data ?? []
    const ids = new Set(list.map((p) => p.id))
    const map = new Map()
    for (const p of list) {
      const key = ids.has(p.manager_id) ? p.manager_id : null
      map.set(key, [...(map.get(key) ?? []), p])
    }
    return map
  }, [chart.data])
  return (
    <>
      <PageHeader title="Org chart" text="Who reports to whom." />
      <Load from={chart}>
        {(d) =>
          d.length ? (
            <ul className="card p-4 sm:p-6">
              {(children.get(null) ?? []).map((p) => <Branch key={p.id} person={p} open>{children}</Branch>)}
            </ul>
          ) : (
            <Empty>No employees yet</Empty>
          )
        }
      </Load>
    </>
  )
}
