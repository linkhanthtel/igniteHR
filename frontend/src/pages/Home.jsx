import { Chart, LeaveBars, REST } from '../charts'
import { api, fmtDate, fmtDay, useApi } from '../lib'
import { useMe } from '../session'
import { Badge, Bars, Button, Card, Empty, Load, PageHeader, Stat, TextLink, useUI } from '../ui'

export function ClockCard({ onChange }) {
  const status = useApi('/attendance/today')
  const ui = useUI()
  const clock = async (path, done) => {
    await ui.act(() => api.post(path), done)
    status.reload()
    onChange?.()
  }
  const s = status.data
  return (
    <Card title="Today">
      {s && (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-medium">{s.clocked_in ? `Clocked in since ${s.since}` : 'You are not clocked in'}</p>
            <p className="text-sm text-muted">
              {s.entries.length
                ? s.entries.map((e) => `${e.clock_in} to ${e.clock_out ?? 'now'}`).join(', ')
                : 'No time recorded today'}
            </p>
          </div>
          {s.clocked_in ? (
            <Button onClick={() => clock('/attendance/clock-out', 'Clocked out')}>Clock out</Button>
          ) : (
            <Button variant="primary" onClick={() => clock('/attendance/clock-in', 'Clocked in')}>Clock in</Button>
          )}
        </div>
      )}
    </Card>
  )
}

function DateList({ rows, empty }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  return (
    <ul className="divide-y divide-line">
      {rows.map((r, i) => (
        <li key={i} className="flex justify-between gap-4 px-4 py-2.5">
          <span className="min-w-0">{r.text}</span>
          <span className="shrink-0 text-sm text-muted">{fmtDay(r.date)}</span>
        </li>
      ))}
    </ul>
  )
}

function MyHours() {
  const { data } = useApi('/insights/me')
  if (!data) return null
  const rows = data.hours.map((w) => ({
    label: fmtDate(w.date, { day: 'numeric', month: 'short' }), fullLabel: `Week of ${fmtDate(w.date)}`, hours: w.hours,
  }))
  const finished = rows.slice(0, -1).filter((w) => w.hours > 0)
  const average = finished.reduce((sum, w) => sum + w.hours, 0) / finished.length
  return (
    <Chart
      title="Your hours by week" rowHeading="Week" data={rows} series={[{ key: 'hours', name: 'Hours' }]}
      format={(n) => `${n} h`}
      summary={finished.length > 0 && `You worked ${average.toFixed(1)} hours a week on average. This week so far: ${rows.at(-1).hours} hours.`}
      empty="Your hours appear here once you clock in and out"
    />
  )
}

function TeamAttendance() {
  const { data } = useApi('/insights/team')
  if (!data) return null
  const rows = data.attendance.map((d) => ({
    ...d, label: fmtDate(d.date, { day: 'numeric', month: 'short' }), fullLabel: fmtDay(d.date),
  }))
  const sum = (key) => rows.reduce((n, r) => n + r[key], 0)
  const arrived = sum('on_time') + sum('late')
  return (
    <Chart
      title="Team attendance, last 10 working days" kind="stacked" rowHeading="Day" data={rows} whole
      series={[
        { key: 'on_time', name: 'On time' },
        { key: 'late', name: 'Late' },
        { key: 'on_leave', name: 'On leave' },
        { key: 'not_in', name: 'Not in', color: REST },
      ]}
      summary={arrived > 0 && `${Math.round((sum('on_time') / arrived) * 100)}% of arrivals were on time.`}
    />
  )
}

export default function Home() {
  const me = useMe()
  const page = useApi('/dashboard')
  return (
    <>
      <PageHeader title={`Hello, ${me.name.split(' ')[0]}`} text={fmtDate(me.today, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })} />
      <Load from={page}>
        {(d) => (
          <div className="space-y-5">
            {d.team && (
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label={me.isAdmin ? 'Employees' : 'People in your team'} value={d.team.headcount} to="/people" />
                <Stat label="On leave today" value={d.team.attendance.on_leave ?? 0} to="/attendance?tab=day" />
                <Stat label="Leave to approve" value={d.team.pending_leave} to="/leave?tab=team" />
                <Stat label="Expenses to approve" value={d.team.pending_expenses} to="/expenses?tab=team" />
              </div>
            )}
            <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
              <div className="space-y-5">
                <ClockCard onChange={page.reload} />
                {d.team && <TeamAttendance />}
                <MyHours />
                <Card title="Announcements" action={<TextLink to="/announcements">See all</TextLink>} flush>
                  {d.announcements.length ? (
                    <ul className="divide-y divide-line">
                      {d.announcements.map((a) => (
                        <li key={a.id} className="px-4 py-3">
                          <p className="font-medium">{a.title}</p>
                          <p className="line-clamp-2 whitespace-pre-line text-muted">{a.body}</p>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <Empty>No announcements yet</Empty>
                  )}
                </Card>
                {d.departments && (
                  <Card title="Employees by department"><Bars rows={d.departments} /></Card>
                )}
              </div>
              <div className="space-y-5">
                <Card title="Your leave" action={<TextLink to="/leave">Request leave</TextLink>}>
                  <LeaveBars balances={d.balances} />
                </Card>
                <Card title="Your tasks" action={<TextLink to="/tasks">Open tasks</TextLink>}>
                  <p>{d.open_tasks ? `${d.open_tasks} to complete` : 'You are all caught up'}</p>
                  {d.open_jobs > 0 && (
                    <p className="mt-1">
                      <TextLink to="/recruitment">{d.open_jobs} open {d.open_jobs === 1 ? 'job' : 'jobs'}</TextLink>
                    </p>
                  )}
                </Card>
                {d.expiring_documents?.length > 0 && (
                  <Card title="Documents expiring soon" flush>
                    <ul className="divide-y divide-line">
                      {d.expiring_documents.map((x) => (
                        <li key={x.id} className="flex items-center justify-between gap-4 px-4 py-2.5">
                          <TextLink to={x.employee_id ? `/people/${x.employee_id}?tab=documents` : '/documents'}>
                            {x.title}{x.employee ? `, ${x.employee}` : ''}
                          </TextLink>
                          <Badge tone={x.expires_on < me.today ? 'bad' : 'warn'}>{fmtDate(x.expires_on)}</Badge>
                        </li>
                      ))}
                    </ul>
                  </Card>
                )}
                <Card title="Coming up" flush>
                  <DateList
                    empty="Nothing in the next 30 days"
                    rows={d.events.map((e) => ({ date: e.date, text: `${e.name}: ${e.what.toLowerCase()}` }))}
                  />
                </Card>
                <Card title="Public holidays" flush>
                  <DateList empty="No upcoming holidays" rows={d.holidays.map((h) => ({ date: h.date, text: h.name }))} />
                </Card>
              </div>
            </div>
          </div>
        )}
      </Load>
    </>
  )
}
