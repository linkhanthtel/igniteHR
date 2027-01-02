import { useNavigate, useParams } from 'react-router-dom'
import { Chart } from '../charts'
import { api, fmtDateTime, money, moneyShort, monthName, MONTHS, shortMonth, useApi } from '../lib'
import { useMe } from '../session'
import { Badge, Button, Card, Form, LinkButton, Load, PageHeader, Stat, Table, TextLink, useUI } from '../ui'

export function Payroll() {
  const me = useMe()
  const ui = useUI()
  const navigate = useNavigate()
  const runs = useApi('/payroll/runs')
  const [year, month] = me.today.split('-').map(Number)
  const create = () =>
    ui.form({
      title: 'Run payroll', submit: 'Create draft',
      text: 'This creates a draft for everyone employed in the month. Nothing is final until you finalize it.',
      initial: { year, month },
      fields: [
        { name: 'month', label: 'Month', type: 'select', options: MONTHS, required: true },
        { name: 'year', label: 'Year', type: 'number', min: 2000, max: 2100, required: true },
      ],
      onSubmit: async (v) => navigate(`/payroll/${(await api.post('/payroll/runs', v)).id}`),
    })
  return (
    <>
      <PageHeader title="Payroll" text="Allowances, tax and other deductions are set up in Settings, under Pay.">
        <Button variant="primary" onClick={create}>Run payroll</Button>
      </PageHeader>
      <div className="card">
        <Load from={runs}>
          {(rows) => (
            <Table
              rows={rows} empty="No payroll yet. Run payroll to create the first draft"
              columns={[
                ['Month', (r) => <TextLink to={`/payroll/${r.id}`}>{monthName(r.year, r.month)}</TextLink>],
                ['Status', (r) => <Badge status={r.status} />],
                ['Employees', (r) => r.employees, 'right'],
                ['Gross', (r) => money(r.gross), 'right'],
                ['Deductions', (r) => money(r.deductions), 'right'],
                ['Net', (r) => money(r.net), 'right'],
              ]}
            />
          )}
        </Load>
      </div>
    </>
  )
}

export function PayrollRun() {
  const { id } = useParams()
  const ui = useUI()
  const navigate = useNavigate()
  const run = useApi(`/payroll/runs/${id}`)
  const ask = (action, title, text, submit, done, danger) =>
    ui.form({ title, text, submit, done, danger, onSubmit: () => api.post(`/payroll/runs/${id}/${action}`).then(run.reload) })
  const remove = () =>
    ui.form({
      title: 'Delete this draft?', text: 'Bonuses and deductions added by hand are lost.', submit: 'Delete draft', danger: true, done: 'Draft deleted',
      onSubmit: () => api.delete(`/payroll/runs/${id}`).then(() => navigate('/payroll')),
    })
  return (
    <Load from={run}>
      {(r) => (
        <>
          <PageHeader title={`Payroll for ${monthName(r.year, r.month)}`} back={{ to: '/payroll', label: 'payroll' }}>
            {r.status === 'draft' && <Button onClick={remove}>Delete draft</Button>}
            {r.status === 'draft' && <Button onClick={() => ui.act(() => api.post(`/payroll/runs/${id}/recalculate`).then(run.reload), 'Recalculated with current salaries and leave')}>Recalculate</Button>}
            {r.status === 'finalized' && <Button onClick={() => ask('reopen', 'Reopen payroll?', 'Employees cannot see their payslips until you finalize again.', 'Reopen', 'Payroll reopened')}>Reopen</Button>}
            {r.status !== 'draft' && <LinkButton href={`/api/payroll/runs/${id}/export`}>Export payments CSV</LinkButton>}
            {r.status === 'draft' && <Button variant="primary" onClick={() => ask('finalize', 'Finalize payroll?', 'Amounts are recalculated and locked, and employees are told that their payslip is ready.', 'Finalize', 'Payroll finalized')}>Finalize</Button>}
            {r.status === 'finalized' && <Button variant="primary" onClick={() => ask('paid', 'Mark as paid?', 'Do this once the bank transfers are sent. Paid payroll cannot be reopened.', 'Mark as paid', 'Payroll marked as paid')}>Mark as paid</Button>}
          </PageHeader>
          {r.missing_salary.length > 0 && (
            <p className="mb-5 rounded-md bg-warn-soft px-4 py-3 text-warn">
              No salary set, so not included:{' '}
              {r.missing_salary.map((p, i) => (
                <span key={p.id}>{i > 0 && ', '}<TextLink to={`/people/${p.id}?tab=pay`}>{p.name}</TextLink></span>
              ))}
            </p>
          )}
          <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Status" value={<Badge status={r.status} />} />
            <Stat label="Gross" value={money(r.gross)} />
            <Stat label="Deductions" value={money(r.deductions)} />
            <Stat label="Net to pay" value={money(r.net)} />
          </div>
          <div className="card">
            <Table
              rows={r.payslips} empty="No one with a salary was employed in this month"
              columns={[
                ['Employee', (s) => <TextLink to={`/payslips/${s.id}`}>{s.employee.name}</TextLink>],
                ['Days paid', (s) => `${s.paid_days} of ${s.working_days}`, 'right'],
                ['Gross', (s) => money(s.gross), 'right'],
                ['Deductions', (s) => money(s.deductions), 'right'],
                ['Net', (s) => <strong className="font-semibold">{money(s.net)}</strong>, 'right'],
              ]}
            />
          </div>
        </>
      )}
    </Load>
  )
}

function PayTrend({ slips }) {
  const rows = slips.slice(0, 12).reverse().map((s) => ({
    label: shortMonth(s.year, s.month), fullLabel: monthName(s.year, s.month), net: s.net, deductions: s.deductions,
  }))
  const latest = rows.at(-1)
  return (
    <div className="mb-5">
      <Chart
        title="Your pay by month" kind="stacked" data={rows} format={money} axisFormat={moneyShort}
        series={[{ key: 'net', name: 'Paid to you' }, { key: 'deductions', name: 'Deductions' }]}
        summary={`In ${latest.fullLabel} you received ${money(latest.net)} after ${money(latest.deductions)} in deductions.`}
      />
    </div>
  )
}

export function Payslips() {
  const list = useApi('/payroll/payslips')
  return (
    <>
      <PageHeader title="My payslips" />
      {list.data?.length > 1 && <PayTrend slips={list.data} />}
      <div className="card">
        <Load from={list}>
          {(rows) => (
            <Table
              rows={rows} empty="Your payslips appear here once payroll is finalized"
              columns={[
                ['Month', (s) => <TextLink to={`/payslips/${s.id}`}>{monthName(s.year, s.month)}</TextLink>],
                ['Status', (s) => <Badge status={s.status} />],
                ['Gross', (s) => money(s.gross), 'right'],
                ['Deductions', (s) => money(s.deductions), 'right'],
                ['Net', (s) => money(s.net), 'right'],
              ]}
            />
          )}
        </Load>
      </div>
    </>
  )
}

export function Payslip() {
  const { id } = useParams()
  const me = useMe()
  const ui = useUI()
  const slip = useApi(`/payroll/payslips/${id}`)
  return (
    <Load from={slip}>
      {(s) => {
        const editable = me.isAdmin && s.status === 'draft'
        const removeLine = (x) => ui.act(() => api.delete(`/payroll/payslips/${id}/lines/${x.id}`).then(slip.reload), 'Line removed')
        const section = (title, kind, total) => (
          <section>
            <h2 className="border-b border-line pb-2 font-semibold">{title}</h2>
            {s.lines.filter((x) => x.kind === kind).map((x) => (
              <div key={x.id} className="flex items-center justify-between gap-4 border-b border-line py-2">
                <span>{x.label}</span>
                <span className="flex items-center gap-3">
                  {editable && x.manual && <Button small onClick={() => removeLine(x)}>Remove</Button>}
                  <span className="tabular-nums">{money(x.amount)}</span>
                </span>
              </div>
            ))}
            <div className="flex justify-between py-2 font-medium">
              <span>Total</span><span className="tabular-nums">{money(total)}</span>
            </div>
          </section>
        )
        return (
          <>
            <PageHeader
              title={`Payslip for ${monthName(s.year, s.month)}`}
              back={me.isAdmin && s.employee.id !== me.id ? { to: `/payroll/${s.run_id}`, label: 'payroll' } : { to: '/payslips', label: 'my payslips' }}
            >
              <Button onClick={() => window.print()}>Print or save as PDF</Button>
            </PageHeader>
            <div className="grid items-start gap-5 lg:grid-cols-[2fr_1fr] print:block">
              <div className="card p-5 sm:p-7 print:border-0 print:p-0">
                <div className="mb-6 flex flex-wrap justify-between gap-4">
                  <div>
                    <p className="text-lg font-semibold">{s.company}</p>
                    <p>{s.employee.name}, {s.code}</p>
                    <p className="text-muted">{[s.employee.job_title, s.department].filter(Boolean).join(', ')}</p>
                  </div>
                  <div className="sm:text-right">
                    <p><Badge status={s.status} /></p>
                    <p className="mt-1 text-muted">{s.paid_days} of {s.working_days} working days paid</p>
                    {s.bank_account && <p className="text-muted">{s.bank_name}, {s.bank_account}</p>}
                  </div>
                </div>
                <div className="grid gap-8 sm:grid-cols-2">
                  {section('Earnings', 'earning', s.gross)}
                  {section('Deductions', 'deduction', s.deductions)}
                </div>
                <div className="mt-6 flex items-baseline justify-between border-t-2 border-ink pt-3">
                  <span className="font-semibold">Net pay</span>
                  <span className="text-2xl font-semibold tracking-tight">{money(s.net)}</span>
                </div>
              </div>
              {editable && (
                <Card title="Add a one-off line" className="no-print">
                  <Form
                    key={s.lines.length} submit="Add"
                    fields={[
                      { name: 'kind', label: 'Type', type: 'select', options: [['earning', 'Earning'], ['deduction', 'Deduction']], required: true, full: true, value: 'earning' },
                      { name: 'label', label: 'Description', required: true, full: true, max: 100 },
                      { name: 'amount', label: 'Amount', type: 'number', min: '0.01', step: '0.01', required: true, full: true },
                    ]}
                    onSubmit={async (v) => {
                      await api.post(`/payroll/payslips/${id}/lines`, v)
                      slip.reload()
                      ui.toast('Line added')
                    }}
                  />
                </Card>
              )}
            </div>
            <p className="mt-4 hidden text-sm print:block">Printed {fmtDateTime(new Date().toISOString())}</p>
          </>
        )
      }}
    </Load>
  )
}
