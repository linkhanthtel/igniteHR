import { useState } from 'react'
import { money, useApi } from '../lib'
import { useMe } from '../session'
import { Bars, Card, Filters, Labelled, LinkButton, Load, PageHeader, Select, Stat, Table } from '../ui'

export default function Reports() {
  const me = useMe()
  const current = Number(me.today.slice(0, 4))
  const [year, setYear] = useState(String(current))
  const report = useApi(`/reports?year=${year}`)
  return (
    <>
      <PageHeader title="Reports" />
      <Filters>
        <Labelled text="Year">
          <Select options={Array.from({ length: 6 }, (_, i) => [current - i, current - i])} value={year} onChange={(e) => setYear(e.target.value)} />
        </Labelled>
      </Filters>
      <Load from={report}>
        {(r) => (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Employees" value={r.headcount} />
              <Stat label="Joined" value={r.joined} />
              <Stat label="Left" value={r.left} />
              <Stat label="Turnover" value={`${r.turnover}%`} />
            </div>
            <div className="grid items-start gap-5 lg:grid-cols-2">
              <Card title={`Gross payroll by month, ${year}`}><Bars rows={r.payroll} format={money} empty="No finalized payroll in this year" /></Card>
              <Card title={`Joined and left by month, ${year}`} flush>
                <Table
                  rows={r.movement.filter((x) => x.joined || x.left)} rowKey={(x) => x.label} empty="No one joined or left in this year"
                  columns={[['Month', (x) => x.label], ['Joined', (x) => x.joined, 'right'], ['Left', (x) => x.left, 'right']]}
                />
              </Card>
              <Card title={`Approved leave in days, ${year}`}><Bars rows={r.leave} empty="No approved leave in this year" /></Card>
              <Card title={`Approved expenses, ${year}`}><Bars rows={r.expenses} format={money} empty="No approved expenses in this year" /></Card>
              <Card title="Current employees by department"><Bars rows={r.departments} /></Card>
              <Card title="Current employees by type"><Bars rows={r.employment_types} /></Card>
            </div>
            <Card title={`Downloads for ${year}`}>
              <div className="flex flex-wrap gap-2">
                <LinkButton href={`/api/reports/leave-balances?year=${year}`}>Leave balances CSV</LinkButton>
                <LinkButton href={`/api/reports/attendance-summary?start=${year}-01-01&end=${year}-12-31`}>Attendance summary CSV</LinkButton>
                <LinkButton href="/api/employees/export">All employees CSV</LinkButton>
              </div>
            </Card>
          </div>
        )}
      </Load>
    </>
  )
}
