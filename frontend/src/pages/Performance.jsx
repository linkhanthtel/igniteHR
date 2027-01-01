import { api, fmtDate, useApi } from '../lib'
import { useMe } from '../session'
import { Actions, Badge, Button, Card, Empty, Load, PageHeader, Progress, Table, Tabs, useTab, useUI } from '../ui'
import { personOptions } from './People'

const RATINGS = [[1, '1, needs improvement'], [2, '2, partly meets expectations'], [3, '3, meets expectations'], [4, '4, exceeds expectations'], [5, '5, outstanding']]
const ratingText = (n) => RATINGS.find(([v]) => v === n)?.[1] ?? 'Not rated'

export default function Performance() {
  const me = useMe()
  const [tab, setTab] = useTab('mine')
  return (
    <>
      <PageHeader title="Performance" />
      <Tabs
        value={tab} onChange={setTab}
        tabs={[['mine', 'My reviews'], me.hasTeam && ['team', 'Team reviews'], ['goals', 'My goals'], me.hasTeam && ['team-goals', 'Team goals'], me.isAdmin && ['cycles', 'Review cycles']]}
      />
      {tab === 'goals' ? <Goals key="mine" scope="mine" />
        : tab === 'team-goals' && me.hasTeam ? <Goals key="team" scope="team" />
        : tab === 'cycles' && me.isAdmin ? <Cycles />
        : tab === 'team' && me.hasTeam ? <TeamReviews />
        : <MyReviews />}
    </>
  )
}

function useReviewForm(reload) {
  const ui = useUI()
  return (r, side) => {
    const own = side === 'self'
    ui.form({
      title: own ? `Self review: ${r.cycle}` : `Review for ${r.employee.name}`,
      submit: 'Save', done: 'Review saved',
      initial: { text: r[`${side}_text`], rating: r[`${side}_rating`] },
      fields: [
        {
          name: 'text', label: own ? 'What went well, and what would you like to improve?' : 'Feedback', type: 'textarea', rows: 8,
          help: !own && r.self_submitted ? `Self review (${ratingText(r.self_rating)}): ${r.self_text}` : undefined,
        },
        { name: 'rating', label: 'Rating', type: 'select', options: RATINGS, full: true },
        { name: 'submit', label: own ? 'Submit to my manager. I cannot edit it afterwards' : 'Share with the employee. I cannot edit it afterwards', type: 'checkbox' },
      ],
      onSubmit: (v) => api.put(`/performance/reviews/${r.id}`, { ...v, text: v.text ?? '' }).then(reload),
    })
  }
}

function ReviewText({ title, text, rating, missing }) {
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      {text ? (
        <>
          <p className="text-sm text-muted">{ratingText(rating)}</p>
          <p className="mt-2 max-w-prose whitespace-pre-line">{text}</p>
        </>
      ) : (
        <p className="text-muted">{missing}</p>
      )}
    </div>
  )
}

function MyReviews() {
  const list = useApi('/performance/reviews')
  const write = useReviewForm(list.reload)
  return (
    <Load from={list}>
      {(rows) =>
        rows.length ? (
          <div className="space-y-5">
            {rows.map((r) => (
              <Card
                key={r.id} title={r.cycle}
                action={r.can_self_review ? <Button small variant="primary" onClick={() => write(r, 'self')}>{r.self_text ? 'Continue self review' : 'Write self review'}</Button> : null}
              >
                <p className="mb-5 text-muted">
                  {r.cycle_status === 'closed' ? 'Closed' : `Due ${fmtDate(r.due_date)}`}
                  {r.reviewer && `. Reviewed by ${r.reviewer.name}`}
                </p>
                <div className="grid gap-6 md:grid-cols-2">
                  <ReviewText title={`Your self review${r.self_text && !r.self_submitted ? ' (draft)' : ''}`} text={r.self_text} rating={r.self_rating} missing="Not written yet" />
                  <ReviewText title="Manager feedback" text={r.manager_text} rating={r.manager_rating} missing="Shown here once your manager shares it" />
                </div>
              </Card>
            ))}
          </div>
        ) : (
          <div className="card"><Empty>You have no reviews yet</Empty></div>
        )
      }
    </Load>
  )
}

function TeamReviews() {
  const ui = useUI()
  const list = useApi('/performance/reviews?scope=team')
  const write = useReviewForm(list.reload)
  const view = (r) =>
    ui.show({
      title: `${r.employee.name}, ${r.cycle}`,
      body: (
        <div className="space-y-6">
          <ReviewText title="Self review" text={r.self_text} rating={r.self_rating} missing="Not submitted yet" />
          <ReviewText title="Manager feedback" text={r.manager_text} rating={r.manager_rating} missing="Not written yet" />
        </div>
      ),
    })
  return (
    <div className="card">
      <Load from={list}>
        {(rows) => (
          <Table
            rows={rows} empty="No reviews to show. Reviews appear when HR starts a cycle"
            columns={[
              ['Employee', (r) => r.employee.name],
              ['Cycle', (r) => r.cycle],
              ['Reviewer', (r) => r.reviewer?.name ?? 'HR team'],
              ['Self review', (r) => <Badge tone={r.self_submitted ? 'good' : 'warn'}>{r.self_submitted ? 'Submitted' : 'Waiting'}</Badge>],
              ['Manager review', (r) => <Badge tone={r.manager_submitted ? 'good' : 'warn'}>{r.manager_submitted ? 'Shared' : r.manager_text ? 'Draft' : 'Waiting'}</Badge>],
              ['', (r) => (
                <Actions>
                  <Button small onClick={() => view(r)}>View</Button>
                  {r.can_review && <Button small variant="primary" onClick={() => write(r, 'manager')}>Write review</Button>}
                </Actions>
              ), 'right'],
            ]}
          />
        )}
      </Load>
    </div>
  )
}

function Goals({ scope }) {
  const me = useMe()
  const ui = useUI()
  const team = scope === 'team'
  const list = useApi(`/performance/goals?scope=${scope}`)
  const people = useApi(team ? '/employees/options?scope=team' : null)
  const edit = (g) =>
    ui.form({
      title: g ? 'Update goal' : 'Add goal', initial: g ?? { progress: 0 }, done: 'Goal saved',
      fields: [
        ...(team && !g ? [{ name: 'employee_id', label: 'Employee', type: 'select', options: personOptions((people.data ?? []).filter((p) => p.id !== me.id)), required: true, full: true }] : []),
        { name: 'title', label: 'Goal', required: true, full: true, max: 200 },
        { name: 'description', label: 'How will you know it is done?', type: 'textarea', rows: 3 },
        { name: 'due_date', label: 'Due date', type: 'date' },
        { name: 'progress', label: 'Progress in percent', type: 'number', min: 0, max: 100, required: true },
      ],
      onSubmit: (v) => (g ? api.put(`/performance/goals/${g.id}`, v) : api.post('/performance/goals', v)).then(list.reload),
    })
  const remove = (g) =>
    ui.form({ title: 'Delete goal?', text: g.title, submit: 'Delete', danger: true, done: 'Goal deleted', onSubmit: () => api.delete(`/performance/goals/${g.id}`).then(list.reload) })
  return (
    <Card title={team ? 'Team goals' : 'My goals'} flush action={<Button small onClick={() => edit()}>Add goal</Button>}>
      <Load from={list}>
        {(rows) => (
          <Table
            rows={rows} empty="No goals yet"
            columns={[
              ['Goal', (g) => <><p>{g.title}</p>{g.description && <p className="max-w-prose text-sm font-normal whitespace-pre-line text-muted">{g.description}</p>}</>],
              team && ['Employee', (g) => g.employee.name],
              ['Due', (g) => g.due_date && (g.overdue ? <Badge tone="bad">Overdue {fmtDate(g.due_date)}</Badge> : fmtDate(g.due_date))],
              ['Progress', (g) => <Progress value={g.progress} />],
              ['', (g) => (
                <Actions>
                  <Button small onClick={() => edit(g)}>Update</Button>
                  <Button small onClick={() => remove(g)}>Delete</Button>
                </Actions>
              ), 'right'],
            ]}
          />
        )}
      </Load>
    </Card>
  )
}

function Cycles() {
  const ui = useUI()
  const list = useApi('/performance/cycles')
  const start = () =>
    ui.form({
      title: 'Start review cycle', submit: 'Start cycle', done: 'Review cycle started',
      text: 'Everyone currently employed gets a self review, and their manager is asked for feedback.',
      fields: [
        { name: 'name', label: 'Name', required: true, full: true, max: 100 },
        { name: 'due_date', label: 'Due date', type: 'date', required: true },
      ],
      onSubmit: (v) => api.post('/performance/cycles', v).then(list.reload),
    })
  const close = (c) =>
    ui.form({ title: `Close ${c.name}?`, text: 'Unfinished reviews can no longer be submitted.', submit: 'Close cycle', danger: true, done: 'Cycle closed', onSubmit: () => api.post(`/performance/cycles/${c.id}/close`).then(list.reload) })
  return (
    <Card title="Review cycles" flush action={<Button small onClick={start}>Start cycle</Button>}>
      <Load from={list}>
        {(rows) => (
          <Table
            rows={rows} empty="No review cycles yet"
            columns={[
              ['Name', (c) => c.name],
              ['Due', (c) => fmtDate(c.due_date)],
              ['Self reviews', (c) => `${c.self_done} of ${c.total}`, 'right'],
              ['Manager reviews', (c) => `${c.manager_done} of ${c.total}`, 'right'],
              ['Status', (c) => <Badge status={c.status} />],
              ['', (c) => c.status === 'open' && <Button small onClick={() => close(c)}>Close cycle</Button>, 'right'],
            ]}
          />
        )}
      </Load>
    </Card>
  )
}
