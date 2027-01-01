import { useParams } from 'react-router-dom'
import { api, days, fmtDate, fmtDateTime, fmtRange, label, money, options, useApi } from '../lib'
import { useMe } from '../session'
import { Badge, Button, Card, Details, FileLink, Load, PageHeader, Table, Tabs, TextLink, useTab, useUI } from '../ui'
import { EMPLOYMENT, nameOptions, personOptions, showPassword } from './People'
import { TaskTable } from './Company'

const PERSONAL = [
  { name: 'phone', label: 'Phone', type: 'tel', max: 40 },
  { name: 'personal_email', label: 'Personal email', type: 'email' },
  { name: 'date_of_birth', label: 'Date of birth', type: 'date' },
  { name: 'gender', label: 'Gender', max: 30 },
  { name: 'address', label: 'Address', full: true, max: 300 },
  { name: 'emergency_name', label: 'Emergency contact', max: 100 },
  { name: 'emergency_relationship', label: 'Relationship', max: 60 },
  { name: 'emergency_phone', label: 'Emergency phone', type: 'tel', max: 40 },
]
const BANK = [
  { name: 'bank_name', label: 'Bank', max: 100 },
  { name: 'bank_account', label: 'Account number', max: 60 },
  { name: 'tax_id', label: 'Tax ID', max: 60 },
]

export default function Employee() {
  const { id } = useParams()
  const page = useApi(`/employees/${id}`)
  return <Load from={page}>{(e) => <Profile e={e} reload={page.reload} />}</Load>
}

function Profile({ e, reload }) {
  const me = useMe()
  const ui = useUI()
  const [tab, setTab] = useTab('overview')
  const { access } = e
  const own = e.id === me.id

  const edit = (title, fields) =>
    ui.form({
      title, fields, initial: e, done: 'Saved',
      onSubmit: async (v) => {
        await api.patch(`/employees/${e.id}`, v)
        reload()
      },
    })
  const editJob = async () => {
    const lists = await ui.act(() => Promise.all([api.get('/departments'), api.get('/employees/options')]))
    if (!lists) return
    edit('Edit job details', [
      { name: 'first_name', label: 'First name', required: true, max: 80 },
      { name: 'last_name', label: 'Last name', required: true, max: 80 },
      { name: 'work_email', label: 'Work email', type: 'email', required: true, full: true },
      { name: 'job_title', label: 'Job title', required: true, max: 100 },
      { name: 'department_id', label: 'Department', type: 'select', options: nameOptions(lists[0]) },
      { name: 'manager_id', label: 'Manager', type: 'select', options: personOptions(lists[1].filter((p) => p.id !== e.id)) },
      { name: 'employment_type', label: 'Employment type', type: 'select', options: EMPLOYMENT, required: true },
      { name: 'location', label: 'Location', max: 100 },
      { name: 'hire_date', label: 'Start date', type: 'date', required: true },
      { name: 'probation_end', label: 'Probation ends', type: 'date' },
    ])
  }

  return (
    <>
      <PageHeader title={e.name} text={[e.job_title, e.department].filter(Boolean).join(', ')} back={{ to: '/people', label: 'directory' }}>
        {access.admin && <Button onClick={editJob}>Edit job details</Button>}
      </PageHeader>
      {e.termination_date && (
        <p className="mb-5 rounded-md bg-warn-soft px-4 py-3 text-warn">
          {e.status === 'left' ? 'Left on' : 'Last working day is'} {fmtDate(e.termination_date)}
          {e.termination_reason && `. Reason: ${e.termination_reason}`}
        </p>
      )}
      <Tabs
        value={tab} onChange={setTab}
        tabs={[
          ['overview', 'Overview'],
          access.personal && ['personal', 'Personal'],
          access.pay && ['pay', 'Pay'],
          access.job && ['leave', 'Leave'],
          access.personal && ['documents', 'Documents'],
          access.job && ['tasks', 'Checklist'],
          access.admin && ['account', 'Account'],
        ]}
      />
      {tab === 'overview' && (
        <div className="grid items-start gap-5 lg:grid-cols-[2fr_1fr]">
          <Card title="Job">
            <Details
              items={[
                ['Employee ID', e.code],
                ['Work email', <a key="m" href={`mailto:${e.work_email}`} className="text-accent hover:underline">{e.work_email}</a>],
                ['Phone', e.phone],
                ['Department', e.department],
                ['Manager', e.manager && <TextLink to={`/people/${e.manager.id}`}>{e.manager.name}</TextLink>],
                ['Location', e.location],
                access.job && ['Employment type', label(e.employment_type)],
                access.job && ['Start date', fmtDate(e.hire_date)],
                access.job && ['Probation ends', fmtDate(e.probation_end)],
              ]}
            />
          </Card>
          {e.reports.length > 0 && (
            <Card title="Direct reports" flush>
              <ul className="divide-y divide-line">
                {e.reports.map((r) => (
                  <li key={r.id} className="px-4 py-2.5">
                    <TextLink to={`/people/${r.id}`}>{r.name}</TextLink>
                    <p className="text-sm text-muted">{r.job_title}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      )}
      {tab === 'personal' && access.personal && (
        <Card title="Personal details" action={<Button small onClick={() => edit('Edit personal details', PERSONAL)}>Edit</Button>}>
          <Details items={PERSONAL.map((f) => [f.label, f.type === 'date' ? fmtDate(e[f.name]) : e[f.name]])} />
        </Card>
      )}
      {tab === 'pay' && access.pay && <Pay e={e} reload={reload} editBank={() => edit('Edit bank details', BANK)} />}
      {tab === 'leave' && access.job && <LeaveTab e={e} />}
      {tab === 'documents' && access.personal && <DocumentList employeeId={e.id} own={own} />}
      {tab === 'tasks' && access.job && <Checklist e={e} />}
      {tab === 'account' && access.admin && <AccountTab e={e} own={own} reload={reload} />}
    </>
  )
}

function Pay({ e, reload, editBank }) {
  const ui = useUI()
  const { admin } = e.access
  const change = () =>
    ui.form({
      title: 'Change salary', done: 'Salary saved',
      text: 'Earlier salaries stay in the history. A date in the middle of a month is prorated in payroll.',
      fields: [
        { name: 'amount', label: 'New monthly salary', type: 'number', min: 0, step: '0.01', required: true },
        { name: 'effective_date', label: 'Effective from', type: 'date', required: true },
        { name: 'reason', label: 'Reason', full: true, max: 200 },
      ],
      onSubmit: (v) => api.post(`/employees/${e.id}/salary`, v).then(reload),
    })
  const remove = (s) =>
    ui.form({
      title: 'Remove salary entry?', text: `${money(s.amount)} from ${fmtDate(s.effective_date)}`, submit: 'Remove', danger: true,
      done: 'Removed', onSubmit: () => api.delete(`/employees/${e.id}/salary/${s.id}`).then(reload),
    })
  return (
    <div className="grid items-start gap-5 lg:grid-cols-[2fr_1fr]">
      <Card title="Salary" action={admin && <Button small onClick={change}>Change salary</Button>} flush>
        <p className="border-b border-line p-4">
          <span className="text-2xl font-semibold tracking-tight">{e.salary == null ? 'Not set' : money(e.salary)}</span>
          {e.salary != null && <span className="text-muted"> per month</span>}
        </p>
        <Table
          rows={e.salary_history} empty="No salary has been recorded"
          columns={[
            ['Effective from', (s) => fmtDate(s.effective_date)],
            ['Reason', (s) => s.reason],
            ['Monthly salary', (s) => money(s.amount), 'right'],
            admin && ['', (s) => <Button small onClick={() => remove(s)}>Remove</Button>, 'right'],
          ]}
        />
      </Card>
      <Card title="Bank and tax" action={<Button small onClick={editBank}>Edit</Button>}>
        <Details items={BANK.map((f) => [f.label, e[f.name]])} />
      </Card>
    </div>
  )
}

function LeaveTab({ e }) {
  const me = useMe()
  const ui = useUI()
  const year = Number(me.today.slice(0, 4))
  const balances = useApi(`/leave/balances?employee_id=${e.id}`)
  const requests = useApi(`/leave/requests?scope=${e.id === me.id ? 'mine' : 'team'}&employee_id=${e.id}&size=50`)
  const adjust = () =>
    ui.form({
      title: 'Adjust leave balance', text: 'Use a negative number to take days away.', done: 'Balance adjusted',
      fields: [
        { name: 'leave_type_id', label: 'Leave type', type: 'select', required: true, options: balances.data.filter((b) => b.remaining !== null).map((b) => [b.leave_type_id, b.name]) },
        { name: 'days', label: 'Days', type: 'number', step: '0.5', required: true },
        { name: 'reason', label: 'Reason', required: true, full: true, max: 200 },
      ],
      onSubmit: (v) => api.post('/leave/adjustments', { ...v, employee_id: e.id, year }).then(balances.reload),
    })
  return (
    <div className="space-y-5">
      <Card title={`Balances for ${year}`} flush action={e.access.admin && balances.data && <Button small onClick={adjust}>Adjust</Button>}>
        <Load from={balances}>{(rows) => <BalanceTable rows={rows} />}</Load>
      </Card>
      <Card title="Leave history" flush>
        <Load from={requests}>
          {(d) => (
            <Table
              rows={d.items} empty="No leave requested"
              columns={[
                ['Type', (r) => r.type],
                ['Dates', (r) => fmtRange(r.start_date, r.end_date)],
                ['Length', (r) => days(r.days)],
                ['Status', (r) => <Badge status={r.status} />],
              ]}
            />
          )}
        </Load>
      </Card>
    </div>
  )
}

export function BalanceTable({ rows }) {
  return (
    <Table
      rows={rows} rowKey={(b) => b.leave_type_id}
      columns={[
        ['Type', (b) => b.name],
        ['Entitlement', (b) => b.entitlement ?? 'No limit', 'right'],
        ['Adjustments', (b) => (Number(b.adjustment) > 0 ? `+${b.adjustment}` : b.adjustment), 'right'],
        ['Used', (b) => b.used, 'right'],
        ['Pending', (b) => b.pending, 'right'],
        ['Remaining', (b) => <strong className="font-semibold">{b.remaining ?? 'No limit'}</strong>, 'right'],
      ]}
    />
  )
}

export const DOC_TYPES = options('policy', 'handbook', 'form', 'contract', 'identification', 'certificate', 'other')

/** Company documents when employeeId is missing, otherwise one person's documents. */
export function DocumentList({ employeeId, own }) {
  const me = useMe()
  const ui = useUI()
  const list = useApi(`/documents${employeeId ? `?employee_id=${employeeId}` : ''}`)
  const add = () =>
    ui.form({
      title: 'Add document', done: 'Document added', submit: 'Upload',
      fields: [
        { name: 'title', label: 'Title', required: true, max: 160 },
        { name: 'category', label: 'Category', type: 'select', options: DOC_TYPES, required: true },
        { name: 'file_id', label: 'File', type: 'file', required: true, help: 'PDF, image, Word, Excel, CSV or text, up to 10 MB' },
        { name: 'expires_on', label: 'Expires on', type: 'date', help: 'HR is reminded 60 days before' },
      ],
      onSubmit: (v) => api.post('/documents', { ...v, employee_id: employeeId ?? null }).then(list.reload),
    })
  const remove = (d) =>
    ui.form({
      title: `Delete ${d.title}?`, text: 'The file is permanently deleted.', submit: 'Delete', danger: true, done: 'Document deleted',
      onSubmit: () => api.delete(`/documents/${d.id}`).then(list.reload),
    })
  return (
    <Card title={employeeId ? 'Private documents' : 'Company documents'} flush action={(me.isAdmin || own) && <Button small onClick={add}>Add document</Button>}>
      <Load from={list}>
        {(rows) => (
          <Table
            rows={rows} empty="No documents yet"
            columns={[
              ['Title', (d) => <FileLink file={d.file}>{d.title}</FileLink>],
              ['Category', (d) => label(d.category)],
              ['Added', (d) => fmtDateTime(d.created_at)],
              ['Expires', (d) => d.expires_on && (d.expires_on < me.today ? <Badge tone="bad">Expired {fmtDate(d.expires_on)}</Badge> : fmtDate(d.expires_on))],
              me.isAdmin && ['', (d) => <Button small onClick={() => remove(d)}>Delete</Button>, 'right'],
            ]}
          />
        )}
      </Load>
    </Card>
  )
}

function Checklist({ e }) {
  const tasks = useApi(`/tasks?employee_id=${e.id}`)
  return (
    <Card title="Tasks about this person" flush>
      <Load from={tasks}>{(rows) => <TaskTable rows={rows} reload={tasks.reload} hideEmployee />}</Load>
    </Card>
  )
}

function AccountTab({ e, own, reload }) {
  const ui = useUI()
  const save = (values) =>
    api.put(`/employees/${e.id}/account`, { role: e.account.role, is_active: e.account.is_active, ...values }).then(reload)
  const reset = () =>
    ui.form({
      title: e.account ? 'Reset password?' : 'Create login?',
      text: e.account ? `${e.name} is signed out everywhere and gets a temporary password.` : `${e.name} gets a temporary password.`,
      submit: e.account ? 'Reset password' : 'Create login',
      onSubmit: async () => {
        const r = await api.post(`/employees/${e.id}/reset-password`)
        reload()
        showPassword(ui, r)
      },
    })
  const changeRole = () =>
    ui.form({
      title: 'Change role', initial: e.account, done: 'Role changed',
      fields: [{
        name: 'role', label: 'Role', type: 'select', required: true, full: true,
        options: [['employee', 'Employee'], ['admin', 'HR admin']],
        help: 'HR admins see every record, including salaries. Managers need no special role: they can approve requests for anyone who reports to them.',
      }],
      onSubmit: save,
    })
  const leave = async () => {
    const people = await ui.act(() => api.get('/employees/options'))
    if (!people) return
    ui.form({
      title: `Set last day for ${e.name}`, submit: 'Confirm', danger: true, done: 'Last day saved',
      text: 'Sign-in stops after this day, later leave is cancelled and the offboarding checklist is created.',
      fields: [
        { name: 'last_day', label: 'Last working day', type: 'date', required: true },
        { name: 'reason', label: 'Reason', max: 300 },
        ...(e.reports.length
          ? [{ name: 'new_manager_id', label: 'New manager for their team', type: 'select', full: true, placeholder: e.manager ? `Their manager, ${e.manager.name}` : 'No manager', options: personOptions(people.filter((p) => p.id !== e.id)) }]
          : []),
      ],
      onSubmit: (v) => api.post(`/employees/${e.id}/terminate`, v).then(reload),
    })
  }
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card title="Login">
        {e.account ? (
          <Details
            items={[
              ['Role', e.account.role === 'admin' ? 'HR admin' : 'Employee'],
              ['Login', e.account.is_active ? 'Enabled' : 'Disabled'],
              ['Last sign in', fmtDateTime(e.account.last_login) || 'Never'],
            ]}
          />
        ) : (
          <p className="text-muted">This person cannot sign in yet.</p>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          {e.account && <Button small onClick={changeRole}>Change role</Button>}
          {!own && <Button small onClick={reset}>{e.account ? 'Reset password' : 'Create login'}</Button>}
          {e.account && !own && (
            <Button small onClick={() => ui.act(() => save({ is_active: !e.account.is_active }), 'Login updated')}>
              {e.account.is_active ? 'Disable login' : 'Enable login'}
            </Button>
          )}
        </div>
      </Card>
      <Card title="Leaving the company">
        {e.termination_date ? (
          <>
            <p className="mb-4">Last working day: {fmtDate(e.termination_date)}</p>
            <Button small onClick={() => ui.act(() => api.post(`/employees/${e.id}/reinstate`).then(reload), 'Employee reinstated')}>Reinstate</Button>
          </>
        ) : (
          <>
            <p className="mb-4 text-muted">Records are kept. Nothing is deleted when someone leaves.</p>
            <Button small onClick={leave}>Set last day</Button>
          </>
        )}
      </Card>
    </div>
  )
}
