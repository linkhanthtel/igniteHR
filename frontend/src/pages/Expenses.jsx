import { useState } from 'react'
import { api, fmtDate, label, money, options, query, useApi } from '../lib'
import { useMe } from '../session'
import { Actions, Badge, Button, FileLink, Filters, Labelled, Load, PageHeader, Pages, Select, Table, Tabs, useTab, useUI } from '../ui'
import { decide } from './Leave'

const CATEGORIES = options('travel', 'meals', 'accommodation', 'equipment', 'training', 'other')

export default function Expenses() {
  const me = useMe()
  const [tab, setTab] = useTab('mine')
  const team = me.hasTeam && tab === 'team'
  return (
    <>
      {me.hasTeam ? (
        <List key={tab} scope={team ? 'team' : 'mine'} tabs={<Tabs value={tab} onChange={setTab} tabs={[['mine', 'My claims'], ['team', 'Team claims']]} />} />
      ) : (
        <List scope="mine" />
      )}
    </>
  )
}

function List({ scope, tabs }) {
  const me = useMe()
  const ui = useUI()
  const team = scope === 'team'
  const [filter, setFilter] = useState({ status: team ? 'pending' : '', page: 1 })
  const list = useApi(`/expenses${query({ ...filter, scope })}`)
  const claim = () =>
    ui.form({
      title: 'New expense claim', submit: 'Send claim', done: 'Claim sent', initial: { spent_on: me.today },
      fields: [
        { name: 'description', label: 'What was it for', required: true, full: true, max: 300 },
        { name: 'category', label: 'Category', type: 'select', options: CATEGORIES, required: true },
        { name: 'amount', label: `Amount in ${me.company.currency}`, type: 'number', min: '0.01', step: '0.01', required: true },
        { name: 'spent_on', label: 'Date', type: 'date', max: me.today, required: true },
        { name: 'receipt_id', label: 'Receipt', type: 'file', help: 'PDF or image, up to 10 MB' },
      ],
      onSubmit: (v) => api.post('/expenses', v).then(list.reload),
    })
  const act = (x, decision) =>
    decide(ui, { path: `/expenses/${x.id}/decision`, decision, reload: list.reload, text: `${x.employee.name}, ${x.description}, ${money(x.amount)}` })
  const withdraw = (x) =>
    ui.form({ title: 'Withdraw this claim?', text: `${x.description}, ${money(x.amount)}`, submit: 'Withdraw', danger: true, done: 'Claim withdrawn', onSubmit: () => api.delete(`/expenses/${x.id}`).then(list.reload) })
  return (
    <>
      <PageHeader title="Expenses"><Button variant="primary" onClick={claim}>New claim</Button></PageHeader>
      {tabs}
      <Filters>
        <Labelled text="Status">
          <Select placeholder="All" options={options('pending', 'approved', 'rejected', 'paid')} value={filter.status} onChange={(e) => setFilter({ status: e.target.value, page: 1 })} />
        </Labelled>
      </Filters>
      <Load from={list}>
        {(d) => (
          <div className="card">
            <Table
              rows={d.items} empty={filter.status === 'pending' ? 'No claims are waiting' : 'No expense claims'}
              columns={[
                team && ['Employee', (x) => x.employee.name],
                ['Description', (x) => x.description],
                ['Category', (x) => label(x.category)],
                ['Date', (x) => fmtDate(x.spent_on)],
                ['Receipt', (x) => x.receipt && <FileLink file={x.receipt}>Download</FileLink>],
                ['Amount', (x) => money(x.amount), 'right'],
                ['Status', (x) => <><Badge status={x.status} />{x.decision_note && <p className="mt-1 text-sm text-muted">{x.decision_note}</p>}</>],
                ['', (x) => (
                  <Actions>
                    {x.can_decide && <Button small variant="primary" onClick={() => act(x, 'approved')}>Approve</Button>}
                    {x.can_decide && <Button small onClick={() => act(x, 'rejected')}>Reject</Button>}
                    {x.can_pay && <Button small onClick={() => ui.act(() => api.post(`/expenses/${x.id}/paid`).then(list.reload), 'Marked as paid')}>Mark as paid</Button>}
                    {x.can_delete && !team && <Button small onClick={() => withdraw(x)}>Withdraw</Button>}
                  </Actions>
                ), 'right'],
              ]}
            />
            <Pages data={d} onChange={(page) => setFilter((f) => ({ ...f, page }))} />
          </div>
        )}
      </Load>
    </>
  )
}
