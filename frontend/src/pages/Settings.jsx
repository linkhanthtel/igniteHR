import { useState } from 'react'
import { api, fmtDate, fmtDateTime, label, money, options, query, useApi, WEEKDAYS } from '../lib'
import { useMe, useSession } from '../session'
import { Actions, Badge, Button, Card, Filters, Form, Labelled, Load, PageHeader, Pages, Select, Table, Tabs, useTab, useUI } from '../ui'
import { currencyOptions, timezoneOptions } from './Auth'

const PAGES = { company: Company, departments: Departments, leave: LeaveTypes, holidays: Holidays, pay: PayComponents, checklists: Checklists, audit: AuditLog }

export default function Settings() {
  const [tab, setTab] = useTab('company')
  const Page = PAGES[tab] ?? Company
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs
        value={tab} onChange={setTab}
        tabs={[['company', 'Company'], ['departments', 'Departments'], ['leave', 'Leave types'], ['holidays', 'Holidays'], ['pay', 'Pay'], ['checklists', 'Checklists'], ['audit', 'Audit log']]}
      />
      <Page />
    </>
  )
}

function Company() {
  const { setMe } = useSession()
  const ui = useUI()
  const company = useApi('/company')
  return (
    <Load from={company}>
      {(c) => (
        <Card className="max-w-2xl">
          <Form
            key={JSON.stringify(c)} initial={c}
            fields={[
              { name: 'name', label: 'Company name', required: true, full: true, max: 100 },
              { name: 'currency', label: 'Currency', type: 'select', options: currencyOptions, required: true, help: 'Changes the symbol only. Amounts are not converted' },
              { name: 'timezone', label: 'Timezone', type: 'select', options: timezoneOptions, required: true },
              { name: 'work_days', label: 'Working days', type: 'days', options: WEEKDAYS.map((d, i) => [i, d]) },
              { name: 'work_start', label: 'Work starts at', type: 'time', required: true },
              { name: 'late_grace_minutes', label: 'Minutes before someone counts as late', type: 'number', min: 0, max: 240, required: true },
            ]}
            onSubmit={async (v) => {
              await api.put('/company', v)
              setMe(await api.get('/auth/me'))
              ui.toast('Settings saved')
              company.reload()
            }}
          />
        </Card>
      )}
    </Load>
  )
}

/** List with add, edit and delete dialogs, used by most settings. */
function Editable({ title, noun, path, listPath = path, fields, columns, text, canEdit = true, canDelete = true, name = (r) => r.name, extra, toolbar }) {
  const ui = useUI()
  const list = useApi(listPath)
  const edit = (row) =>
    ui.form({
      title: row ? `Edit ${noun}` : `Add ${noun}`, fields, initial: row, submit: row ? 'Save' : 'Add', done: 'Saved',
      onSubmit: (v) => (row ? api.put(`${path}/${row.id}`, v) : api.post(path, v)).then(list.reload),
    })
  const remove = (row) =>
    ui.form({ title: `Delete ${noun}?`, text: name(row), submit: 'Delete', danger: true, done: 'Deleted', onSubmit: () => api.delete(`${path}/${row.id}`).then(list.reload) })
  return (
    <>
      {toolbar}
      {text && <p className="mb-4 max-w-prose text-muted">{text}</p>}
      <Card title={title} flush action={<div className="flex flex-wrap gap-2">{extra}<Button small onClick={() => edit()}>Add {noun}</Button></div>}>
        <Load from={list}>
          {(rows) => (
            <Table
              rows={rows} empty="None yet"
              columns={[
                ...columns,
                ['', (r) => (
                  <Actions>
                    {canEdit && <Button small onClick={() => edit(r)}>Edit</Button>}
                    {canDelete && <Button small onClick={() => remove(r)}>Delete</Button>}
                  </Actions>
                ), 'right'],
              ]}
            />
          )}
        </Load>
      </Card>
    </>
  )
}

const active = { name: 'active', label: 'In use', type: 'checkbox', value: true }
const ActiveBadge = (r) => <Badge tone={r.active ? 'good' : 'plain'}>{r.active ? 'In use' : 'Off'}</Badge>

function Departments() {
  return (
    <Editable
      title="Departments" noun="department" path="/departments"
      fields={[{ name: 'name', label: 'Name', required: true, full: true, max: 100 }, { name: 'description', label: 'Description', full: true, max: 300 }]}
      columns={[['Name', (d) => d.name], ['Description', (d) => d.description], ['Employees', (d) => d.headcount, 'right']]}
    />
  )
}

function LeaveTypes() {
  const ui = useUI()
  const me = useMe()
  const last = Number(me.today.slice(0, 4)) - 1
  const carry = () =>
    ui.form({
      title: `Carry over leave from ${last}?`, submit: 'Carry over', done: 'Leave carried over',
      text: `Unused days move into ${last + 1}, up to the limit of each leave type. You can run this again safely: it replaces the previous result.`,
      onSubmit: () => api.post('/leave/carry-over', { from_year: last }),
    })
  return (
    <Editable
      title="Leave types" noun="leave type" path="/leave/types" canDelete={false}
      text="People who join during a year get a share of the yearly days, based on their start month."
      extra={<Button small onClick={carry}>Carry over {last} leave</Button>}
      fields={[
        { name: 'name', label: 'Name', required: true, full: true, max: 80 },
        { name: 'days_per_year', label: 'Days per year', type: 'number', min: 0, max: 366, step: '0.5', help: 'Leave empty for no limit' },
        { name: 'carry_over_max', label: 'Days that can carry over', type: 'number', min: 0, max: 366, step: '0.5', required: true, value: 0 },
        { name: 'paid', label: 'Paid leave. Unpaid days are deducted in payroll', type: 'checkbox', value: true },
        active,
      ]}
      columns={[
        ['Name', (t) => t.name],
        ['Days per year', (t) => t.days_per_year ?? 'No limit', 'right'],
        ['Carry over', (t) => t.carry_over_max, 'right'],
        ['Paid', (t) => (t.paid ? 'Paid' : 'Unpaid')],
        ['Status', ActiveBadge],
      ]}
    />
  )
}

function Holidays() {
  const me = useMe()
  const current = Number(me.today.slice(0, 4))
  const [year, setYear] = useState(current)
  return (
    <Editable
      title={`Public holidays in ${year}`} noun="holiday" path="/holidays" listPath={`/holidays?year=${year}`} canEdit={false}
      toolbar={
        <Filters>
          <Labelled text="Year"><Select options={[current - 1, current, current + 1].map((y) => [y, y])} value={year} onChange={(e) => setYear(Number(e.target.value))} /></Labelled>
        </Filters>
      }
      text="Holidays are not counted as leave or working days. Add them before leave is requested: existing requests keep their length."
      fields={[{ name: 'date', label: 'Date', type: 'date', required: true }, { name: 'name', label: 'Name', required: true, max: 100 }]}
      columns={[['Name', (h) => h.name], ['Date', (h) => fmtDate(h.date, { weekday: 'long', day: 'numeric', month: 'long' })]]}
    />
  )
}

function PayComponents() {
  return (
    <Editable
      title="Allowances and deductions" noun="pay item" path="/payroll/components"
      text="These apply to every payslip. Percentage earnings are based on base pay, and percentage deductions on gross pay. Finalized payroll does not change."
      fields={[
        { name: 'name', label: 'Name', required: true, full: true, max: 80 },
        { name: 'kind', label: 'Type', type: 'select', options: options('earning', 'deduction'), required: true },
        { name: 'calc', label: 'Calculated as', type: 'select', options: [['percent', 'Percentage'], ['fixed', 'Fixed amount']], required: true },
        { name: 'value', label: 'Value', type: 'number', min: 0, step: '0.01', required: true },
        active,
      ]}
      columns={[
        ['Name', (c) => c.name],
        ['Type', (c) => label(c.kind)],
        ['Value', (c) => (c.calc === 'percent' ? `${c.value}%` : money(c.value)), 'right'],
        ['Status', ActiveBadge],
      ]}
    />
  )
}

const WHO = [['employee', 'Employee'], ['manager', 'Their manager'], ['hr', 'HR team']]

function Checklists() {
  const when = (t) => {
    const anchor = t.kind === 'onboarding' ? 'start date' : 'last day'
    if (!t.offset_days) return `On the ${anchor}`
    const n = Math.abs(t.offset_days)
    return `${n} ${n === 1 ? 'day' : 'days'} ${t.offset_days < 0 ? 'before' : 'after'} the ${anchor}`
  }
  return (
    <Editable
      title="Onboarding and offboarding" noun="step" path="/task-templates" name={(t) => t.title}
      text="These steps become tasks when someone joins or gets a last day."
      fields={[
        { name: 'title', label: 'Step', required: true, full: true, max: 200 },
        { name: 'kind', label: 'Checklist', type: 'select', options: options('onboarding', 'offboarding'), required: true },
        { name: 'assignee', label: 'Done by', type: 'select', options: WHO, required: true },
        { name: 'offset_days', label: 'Days from start date or last day', type: 'number', min: -365, max: 365, required: true, value: 0, help: 'Negative means before' },
      ]}
      columns={[
        ['Step', (t) => t.title],
        ['Checklist', (t) => label(t.kind)],
        ['Done by', (t) => WHO.find(([k]) => k === t.assignee)[1]],
        ['Due', when],
      ]}
    />
  )
}

function AuditLog() {
  const [filter, setFilter] = useState({ q: '', page: 1 })
  const list = useApi(`/audit-log${query(filter)}`)
  return (
    <>
      <Filters>
        <Labelled text="Search"><input type="search" className="control sm:w-72" value={filter.q} onChange={(e) => setFilter({ q: e.target.value, page: 1 })} /></Labelled>
      </Filters>
      <Load from={list}>
        {(d) => (
          <div className="card">
            <Table
              rows={d.items} empty="No matching activity"
              columns={[['What', (a) => a.detail], ['Who', (a) => a.actor?.name ?? 'System'], ['When', (a) => fmtDateTime(a.created_at)]]}
            />
            <Pages data={d} onChange={(page) => setFilter((f) => ({ ...f, page }))} />
          </div>
        )}
      </Load>
    </>
  )
}
