import { useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate, fmtDateTime, fmtDay, label, options, useApi } from '../lib'
import { Actions, Badge, Button, Card, Details, Empty, FileLink, Form, Load, PageHeader, Select, Table, TextLink, useUI } from '../ui'
import { EMPLOYMENT, employeeFields, nameOptions, showPassword } from './People'

const STAGES = ['applied', 'screening', 'interview', 'offer', 'hired', 'rejected']
const MOVABLE = options('applied', 'screening', 'interview', 'offer', 'rejected')
const SCORES = [1, 2, 3, 4, 5].map((n) => [n, `${n} of 5`])

const jobFields = (departments) => [
  { name: 'title', label: 'Job title', required: true, full: true, max: 100 },
  { name: 'department_id', label: 'Department', type: 'select', options: nameOptions(departments) },
  { name: 'location', label: 'Location', max: 100 },
  { name: 'employment_type', label: 'Employment type', type: 'select', options: EMPLOYMENT, required: true, value: 'full_time' },
  { name: 'openings', label: 'Openings', type: 'number', min: 1, max: 500, required: true, value: 1 },
  { name: 'status', label: 'Status', type: 'select', options: options('open', 'on_hold', 'closed'), required: true, value: 'open' },
  { name: 'description', label: 'Description', type: 'textarea', rows: 6 },
]

export function Jobs() {
  const ui = useUI()
  const list = useApi('/recruitment/jobs')
  const departments = useApi('/departments')
  const add = () =>
    ui.form({ title: 'Open a job', fields: jobFields(departments.data), submit: 'Open job', done: 'Job opened', onSubmit: (v) => api.post('/recruitment/jobs', v).then(list.reload) })
  return (
    <>
      <PageHeader title="Recruitment"><Button variant="primary" onClick={add}>Open a job</Button></PageHeader>
      <div className="card">
        <Load from={list}>
          {(rows) => (
            <Table
              rows={rows} empty="No jobs yet"
              columns={[
                ['Job', (j) => <TextLink to={`/recruitment/${j.id}`}>{j.title}</TextLink>],
                ['Department', (j) => j.department],
                ['Location', (j) => j.location],
                ['Candidates', (j) => j.candidates, 'right'],
                ['Hired', (j) => `${j.hired} of ${j.openings}`, 'right'],
                ['Status', (j) => <Badge status={j.status} />],
              ]}
            />
          )}
        </Load>
      </div>
    </>
  )
}

export function Job() {
  const { id } = useParams()
  const ui = useUI()
  const job = useApi(`/recruitment/jobs/${id}`)
  const departments = useApi('/departments')
  const edit = () =>
    ui.form({ title: 'Edit job', fields: jobFields(departments.data), initial: job.data, done: 'Saved', onSubmit: (v) => api.put(`/recruitment/jobs/${id}`, v).then(job.reload) })
  const add = () =>
    ui.form({
      title: 'Add candidate', submit: 'Add candidate', done: 'Candidate added',
      fields: [
        { name: 'first_name', label: 'First name', required: true, max: 80 },
        { name: 'last_name', label: 'Last name', required: true, max: 80 },
        { name: 'email', label: 'Email', type: 'email', required: true },
        { name: 'phone', label: 'Phone', type: 'tel', max: 40 },
        { name: 'source', label: 'Source', max: 60, help: 'For example referral or job board', full: true },
        { name: 'resume_id', label: 'Resume', type: 'file' },
      ],
      onSubmit: (v) => api.post(`/recruitment/jobs/${id}/candidates`, v).then(job.reload),
    })
  const move = (c, stage) => ui.act(() => api.put(`/recruitment/candidates/${c.id}/stage`, { stage }).then(job.reload), `${c.name} moved to ${stage}`)
  return (
    <Load from={job}>
      {(j) => (
        <>
          <PageHeader title={j.title} text={[j.department, j.location, label(j.employment_type)].filter(Boolean).join(', ')} back={{ to: '/recruitment', label: 'recruitment' }}>
            <Button onClick={edit}>Edit job</Button>
            {j.status !== 'closed' && <Button variant="primary" onClick={add}>Add candidate</Button>}
          </PageHeader>
          <p className="mb-5 flex flex-wrap items-center gap-3">
            <Badge status={j.status} />
            <span className="text-muted">{j.hired} of {j.openings} hired</span>
          </p>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {STAGES.map((stage) => {
              const people = j.people.filter((c) => c.stage === stage)
              return (
                <Card key={stage} title={`${label(stage)} (${people.length})`} flush>
                  {people.length ? (
                    <ul className="divide-y divide-line">
                      {people.map((c) => (
                        <li key={c.id} className="space-y-2 px-4 py-3">
                          <div>
                            <TextLink to={`/recruitment/candidates/${c.id}`}>{c.name}</TextLink>
                            <p className="text-sm text-muted">{[c.source, `added ${fmtDateTime(c.created_at).split(',')[0]}`].filter(Boolean).join(', ')}</p>
                          </div>
                          {stage !== 'hired' && (
                            <Select aria-label={`Stage for ${c.name}`} options={MOVABLE} value={c.stage} onChange={(e) => move(c, e.target.value)} />
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="px-4 py-5 text-sm text-muted">No candidates</p>
                  )}
                </Card>
              )
            })}
          </div>
          {j.description && <Card title="Description" className="mt-5"><p className="max-w-prose whitespace-pre-line">{j.description}</p></Card>}
        </>
      )}
    </Load>
  )
}

function InterviewResult({ i }) {
  return i.rating ? <><span className="font-medium">{i.rating} of 5.</span> <span className="whitespace-pre-line">{i.feedback}</span></> : <span className="text-muted">No feedback yet</span>
}

export function Candidate() {
  const { id } = useParams()
  const ui = useUI()
  const navigate = useNavigate()
  const page = useApi(`/recruitment/candidates/${id}`)
  const people = useApi('/employees/options')
  const departments = useApi('/departments')
  const interviewers = (people.data ?? []).map((p) => [p.id, p.name])
  return (
    <Load from={page}>
      {(c) => {
        const hired = c.stage === 'hired'
        const interview = () =>
          ui.form({
            title: 'Schedule interview', submit: 'Schedule', done: 'Interview scheduled',
            fields: [
              { name: 'interviewer_id', label: 'Interviewer', type: 'select', options: interviewers, required: true, full: true },
              { name: 'date', label: 'Date', type: 'date', required: true },
              { name: 'time', label: 'Time', type: 'time', required: true },
              { name: 'location', label: 'Place or video link', full: true, max: 200 },
            ],
            onSubmit: (v) => api.post(`/recruitment/candidates/${id}/interviews`, v).then(page.reload),
          })
        const hire = () =>
          ui.form({
            title: `Hire ${c.name}`, submit: 'Hire',
            text: 'This creates their employee record, login and onboarding checklist.',
            fields: employeeFields(departments.data, people.data),
            initial: { first_name: c.first_name, last_name: c.last_name, job_title: c.job.title, department_id: c.job.department_id, location: c.job.location, employment_type: c.job.employment_type },
            onSubmit: async (v) => {
              const made = await api.post(`/recruitment/candidates/${id}/hire`, v)
              navigate(`/people/${made.id}`)
              showPassword(ui, made)
            },
          })
        const erase = () =>
          ui.form({
            title: `Delete ${c.name}?`, text: 'Their details, resume, notes and interviews are permanently erased.', submit: 'Delete', danger: true, done: 'Candidate deleted',
            onSubmit: () => api.delete(`/recruitment/candidates/${id}`).then(() => navigate(`/recruitment/${c.job.id}`)),
          })
        const cancel = (i) =>
          ui.form({ title: 'Cancel interview?', text: `${i.interviewer.name}, ${fmtDay(i.date)} at ${i.time}`, submit: 'Cancel interview', danger: true, done: 'Interview cancelled', onSubmit: () => api.delete(`/recruitment/interviews/${i.id}`).then(page.reload) })
        return (
          <>
            <PageHeader title={c.name} text={`Applied for ${c.job.title}`} back={{ to: `/recruitment/${c.job.id}`, label: c.job.title }}>
              {!hired && <Button onClick={erase}>Delete</Button>}
              {!hired && <Button onClick={interview}>Schedule interview</Button>}
              {!hired && <Button variant="primary" onClick={hire}>Hire</Button>}
            </PageHeader>
            <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
              <div className="space-y-5">
                <Card title="Details">
                  <Details
                    items={[
                      ['Email', <a key="e" className="text-accent hover:underline" href={`mailto:${c.email}`}>{c.email}</a>],
                      ['Phone', c.phone],
                      ['Source', c.source],
                      ['Resume', c.resume && <FileLink file={c.resume} />],
                      ['Stage', hired ? <span key="s"><Badge status="hired" /> <TextLink to={`/people/${c.employee_id}`}>Open profile</TextLink></span> : (
                        <Select key="s" aria-label="Stage" options={MOVABLE} value={c.stage} onChange={(e) => ui.act(() => api.put(`/recruitment/candidates/${id}/stage`, { stage: e.target.value }).then(page.reload), 'Stage updated')} />
                      )],
                    ]}
                  />
                </Card>
                <Card title="Interviews" flush>
                  <Table
                    rows={c.interviews} empty="No interviews scheduled"
                    columns={[
                      ['Interviewer', (i) => i.interviewer.name],
                      ['When', (i) => `${fmtDay(i.date)} at ${i.time}`],
                      ['Feedback', (i) => <div><InterviewResult i={i} /></div>],
                      ['', (i) => !i.rating && <Button small onClick={() => cancel(i)}>Cancel</Button>, 'right'],
                    ]}
                  />
                </Card>
              </div>
              <Card title="Notes">
                <Form
                  key={c.notes.length} submit="Add note"
                  fields={[{ name: 'body', label: 'New note', type: 'textarea', rows: 3, required: true }]}
                  onSubmit={(v) => api.post(`/recruitment/candidates/${id}/notes`, v).then(page.reload)}
                />
                <ul className="mt-5 divide-y divide-line">
                  {c.notes.map((n) => (
                    <li key={n.id} className="py-3">
                      <p className="whitespace-pre-line">{n.body}</p>
                      <p className="mt-1 text-sm text-muted">{n.author}, {fmtDateTime(n.created_at)}</p>
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          </>
        )
      }}
    </Load>
  )
}

export function Interviews() {
  const ui = useUI()
  const list = useApi('/recruitment/interviews')
  const give = (i) =>
    ui.form({
      title: `Feedback on ${i.candidate}`, initial: i, done: 'Feedback saved',
      fields: [
        { name: 'rating', label: 'Score', type: 'select', options: SCORES, required: true, full: true },
        { name: 'feedback', label: 'Feedback', type: 'textarea', rows: 6, required: true },
      ],
      onSubmit: (v) => api.put(`/recruitment/interviews/${i.id}/feedback`, v).then(list.reload),
    })
  return (
    <>
      <PageHeader title="My interviews" text="Interviews where you are the interviewer." />
      <Load from={list}>
        {(rows) =>
          rows.length ? (
            <div className="space-y-4">
              {rows.map((i) => (
                <div key={i.id} className="card flex flex-wrap items-start justify-between gap-4 p-4">
                  <div className="min-w-0 flex-1 basis-64">
                    <p className="font-semibold">{i.candidate}</p>
                    <p className="text-muted">{[i.job, `${fmtDate(i.date)} at ${i.time}`, i.location].filter(Boolean).join(', ')}</p>
                    <div className="mt-2 max-w-prose"><InterviewResult i={i} /></div>
                  </div>
                  <Actions>
                    {i.resume && <span className="self-center"><FileLink file={i.resume}>Resume</FileLink></span>}
                    <Button small onClick={() => give(i)}>{i.rating ? 'Edit feedback' : 'Give feedback'}</Button>
                  </Actions>
                </div>
              ))}
            </div>
          ) : (
            <div className="card"><Empty>You have no interviews</Empty></div>
          )
        }
      </Load>
    </>
  )
}
