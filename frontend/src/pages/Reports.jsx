import { useState } from 'react'
import { Chart } from '../charts'
import { days, fmtDate, money, moneyShort, monthName, query, shortMonth, useApi } from '../lib'
import { useMe } from '../session'
import { Bars, Card, Filters, Labelled, LinkButton, Load, PageHeader, Select, Stat } from '../ui'
import { nameOptions } from './People'

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`

export default function Reports() {
  const me = useMe()
  const current = Number(me.today.slice(0, 4))
  const [filter, setFilter] = useState({ year: '', department_id: '' })
  const report = useApi(`/reports${query(filter)}`)
  const departments = useApi('/departments')
  const set = (v) => setFilter((f) => ({ ...f, ...v }))
  return (
    <>
      <PageHeader title="Reports" />
      <Filters>
        <Labelled text="Period">
          <Select placeholder="Last 12 months" options={Array.from({ length: 6 }, (_, i) => [current - i, current - i])} value={filter.year} onChange={(e) => set({ year: e.target.value })} />
        </Labelled>
        <Labelled text="Department">
          <Select placeholder="All departments" options={nameOptions(departments.data)} value={filter.department_id} onChange={(e) => set({ department_id: e.target.value })} />
        </Labelled>
      </Filters>
      <Load from={report}>
        {(r) => (
          <div className={report.stale ? 'opacity-60' : ''} aria-busy={report.stale}>
            <Figures r={r} oneDepartment={Boolean(filter.department_id)} />
            <Card title="Downloads for the whole company" className="no-print mt-5">
              <div className="flex flex-wrap gap-2">
                <LinkButton href={`/api/reports/leave-balances?year=${filter.year || current}`}>Leave balances {filter.year || current}</LinkButton>
                <LinkButton href={`/api/reports/attendance-summary?start=${r.start}&end=${r.end}`}>Attendance summary</LinkButton>
                <LinkButton href="/api/employees/export">All employees</LinkButton>
              </div>
              <p className="mt-3 text-sm text-muted">CSV files open in Excel, Numbers and Google Sheets.</p>
            </Card>
          </div>
        )}
      </Load>
    </>
  )
}

function Figures({ r, oneDepartment }) {
  const months = r.months.map((m) => ({ ...m, label: shortMonth(m.year, m.month), fullLabel: monthName(m.year, m.month) }))
  const known = months.filter((m) => m.headcount !== null)
  const [from, to] = [known[0]?.headcount, known.at(-1)?.headcount]
  const headcountText =
    known.length > 1 &&
    (from === to
      ? `${plural(to, 'person', 'people')}, the same as in ${known[0].fullLabel}.`
      : `${to > from ? 'Grew' : 'Fell'} from ${from} to ${to} since ${known[0].fullLabel}.`)

  const paid = months.filter((m) => m.net > 0)
  const gross = paid.reduce((n, m) => n + Number(m.net) + Number(m.deductions), 0)
  const leaveDays = r.leave.reduce((n, x) => n + Number(x.value), 0)
  const spent = r.expenses.reduce((n, x) => n + Number(x.value), 0)

  return (
    <div className="space-y-5">
      <p className="text-muted">{fmtDate(r.start)} to {fmtDate(r.end)}</p>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Employees" value={r.headcount} />
        <Stat label="Joined" value={r.joined} />
        <Stat label="Left" value={r.left} />
        <Stat label="Turnover (share who left)" value={`${r.turnover}%`} />
      </div>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="min-w-0 space-y-5">
          <Chart title="Number of employees" kind="line" data={months} whole series={[{ key: 'headcount', name: 'Employees' }]} summary={headcountText} />
          <Chart
            title="Payroll cost" kind="stacked" data={months} format={money} axisFormat={moneyShort}
            series={[{ key: 'net', name: 'Paid to employees' }, { key: 'deductions', name: 'Deductions' }]}
            summary={paid.length > 0 && `${money(gross)} in total over ${plural(paid.length, 'month', 'months')}, or ${money(gross / paid.length)} a month.`}
            empty="No finalized payroll in this period"
          />
          <Card title="Approved expenses">
            {spent > 0 && <p className="mb-3">{money(spent)} in total.</p>}
            <Bars rows={r.expenses} format={money} empty="No approved expenses in this period" />
          </Card>
        </div>
        <div className="min-w-0 space-y-5">
          <Chart
            title="People joining and leaving" data={months} whole
            series={[{ key: 'joined', name: 'Joined' }, { key: 'left', name: 'Left' }]}
            summary={`${plural(r.joined, 'person', 'people')} joined and ${r.left} left.`}
            empty="No one joined or left in this period"
          />
          <Card title="Approved leave in days">
            {leaveDays > 0 && <p className="mb-3">{days(leaveDays)} in total.</p>}
            <Bars rows={r.leave} empty="No approved leave in this period" />
          </Card>
          {!oneDepartment && <Card title="Employees by department"><Bars rows={r.departments} /></Card>}
          <Card title="Employees by type"><Bars rows={r.employment_types} /></Card>
        </div>
      </div>
    </div>
  )
}
