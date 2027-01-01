import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtDate, fmtDateTime, useApi } from '../lib'
import { useMe, useSession } from '../session'
import { Actions, Badge, Button, Card, Empty, Form, Load, PageHeader, Table, Tabs, TextLink, useTab, useUI } from '../ui'
import { passwordField } from './Auth'
import { DocumentList } from './Employee'
import { personOptions } from './People'

// ---------- Tasks ----------
export function TaskTable({ rows, reload, hideEmployee, empty = 'No tasks' }) {
  const ui = useUI()
  const toggle = (t) => ui.act(() => api.put(`/tasks/${t.id}/done`, { done: !t.done }).then(reload), t.done ? 'Task reopened' : 'Task completed')
  const remove = (t) =>
    ui.form({ title: 'Delete task?', text: t.title, submit: 'Delete', danger: true, done: 'Task deleted', onSubmit: () => api.delete(`/tasks/${t.id}`).then(reload) })
  return (
    <Table
      rows={rows} empty={empty}
      columns={[
        ['Task', (t) => t.title],
        !hideEmployee && ['About', (t) => <TextLink to={`/people/${t.employee.id}`}>{t.employee.name}</TextLink>],
        ['Assigned to', (t) => t.assignee?.name ?? 'HR team'],
        ['Due', (t) => t.due_date && fmtDate(t.due_date)],
        ['Status', (t) => <Badge status={t.done ? 'done' : t.overdue ? 'overdue' : 'to_do'} />],
        ['', (t) => (
          <Actions>
            {t.can_complete && <Button small onClick={() => toggle(t)}>{t.done ? 'Reopen' : 'Complete'}</Button>}
            {t.can_delete && <Button small onClick={() => remove(t)}>Delete</Button>}
          </Actions>
        ), 'right'],
      ]}
    />
  )
}

export function Tasks() {
  const me = useMe()
  const ui = useUI()
  const [tab, setTab] = useTab('mine')
  const path = { mine: '/tasks', done: '/tasks?done=true', all: '/tasks?scope=all' }[tab] ?? '/tasks'
  const tasks = useApi(path)
  const team = useApi(me.hasTeam ? '/employees/options?scope=team' : null)
  const add = () => {
    const people = [[me.id, 'Me'], ...personOptions((team.data ?? []).filter((p) => p.id !== me.id))]
    ui.form({
      title: 'Add task', done: 'Task added', submit: 'Add task',
      initial: { employee_id: me.id, assignee_id: me.id },
      fields: [
        { name: 'title', label: 'Task', required: true, full: true, max: 200 },
        { name: 'employee_id', label: 'About', type: 'select', options: people, required: true },
        { name: 'assignee_id', label: 'Assigned to', type: 'select', options: people, placeholder: me.isAdmin ? 'HR team' : 'Choose', required: !me.isAdmin },
        { name: 'due_date', label: 'Due date', type: 'date' },
      ],
      onSubmit: (v) => api.post('/tasks', v).then(tasks.reload),
    })
  }
  return (
    <>
      <PageHeader title="Tasks" text="Onboarding, offboarding and everyday to-dos.">
        <Button variant="primary" onClick={add}>Add task</Button>
      </PageHeader>
      <Tabs value={tab} onChange={setTab} tabs={[['mine', 'To do'], ['done', 'Completed'], me.isAdmin && ['all', 'Everyone']]} />
      <div className="card">
        <Load from={tasks}>{(rows) => <TaskTable rows={rows} reload={tasks.reload} empty={tab === 'done' ? 'No completed tasks' : 'You are all caught up'} />}</Load>
      </div>
    </>
  )
}

// ---------- Announcements ----------
export function Announcements() {
  const me = useMe()
  const ui = useUI()
  const list = useApi('/announcements')
  const fields = [
    { name: 'title', label: 'Title', required: true, full: true, max: 100 },
    { name: 'body', label: 'Message', type: 'textarea', rows: 7, required: true },
    { name: 'pinned', label: 'Keep at the top of the list', type: 'checkbox' },
  ]
  const edit = (a) =>
    ui.form({
      title: a ? 'Edit announcement' : 'New announcement', fields, initial: a, submit: a ? 'Save' : 'Post', done: a ? 'Saved' : 'Announcement posted',
      onSubmit: (v) => (a ? api.put(`/announcements/${a.id}`, v) : api.post('/announcements', v)).then(list.reload),
    })
  const remove = (a) =>
    ui.form({ title: 'Delete announcement?', text: a.title, submit: 'Delete', danger: true, done: 'Deleted', onSubmit: () => api.delete(`/announcements/${a.id}`).then(list.reload) })
  return (
    <>
      <PageHeader title="Announcements">
        {me.isAdmin && <Button variant="primary" onClick={() => edit()}>New announcement</Button>}
      </PageHeader>
      <Load from={list}>
        {(rows) =>
          rows.length ? (
            <div className="max-w-3xl space-y-4">
              {rows.map((a) => (
                <article key={a.id} className="card p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{a.title}</h2>
                      <p className="text-sm text-muted">{a.author}, {fmtDateTime(a.created_at)}</p>
                    </div>
                    {a.pinned && <Badge tone="info">Pinned</Badge>}
                  </div>
                  <p className="mt-3 max-w-prose whitespace-pre-line">{a.body}</p>
                  {me.isAdmin && (
                    <div className="mt-4 flex gap-2">
                      <Button small onClick={() => edit(a)}>Edit</Button>
                      <Button small onClick={() => remove(a)}>Delete</Button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          ) : (
            <div className="card"><Empty>No announcements yet</Empty></div>
          )
        }
      </Load>
    </>
  )
}

// ---------- Documents ----------
export function Documents() {
  const me = useMe()
  return (
    <>
      <PageHeader title="Documents" text="Policies, handbooks and forms for everyone." />
      <DocumentList />
      <p className="mt-4 text-muted">
        Contracts and personal files are in <TextLink to={`/people/${me.id}?tab=documents`}>your profile</TextLink>.
      </p>
    </>
  )
}

// ---------- Notifications ----------
export function Notifications() {
  const navigate = useNavigate()
  const list = useApi('/notifications')
  const read = async (id) => {
    await api.post(`/notifications/read${id ? `?id=${id}` : ''}`)
    window.dispatchEvent(new Event('notifications-read'))
  }
  const open = async (n) => {
    if (!n.read) await read(n.id).catch(() => {})
    if (n.link) navigate(n.link)
    else list.reload()
  }
  return (
    <>
      <PageHeader title="Notifications">
        {list.data?.unread > 0 && <Button onClick={() => read().then(list.reload)}>Mark all as read</Button>}
      </PageHeader>
      <Load from={list}>
        {(d) => (
          <div className="card">
            {d.items.length ? (
              <ul className="divide-y divide-line">
                {d.items.map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => open(n)} className="flex w-full flex-wrap items-baseline justify-between gap-x-4 px-4 py-3 text-left -outline-offset-2 hover:bg-canvas">
                      <span className={n.read ? 'text-muted' : 'font-medium'}>{n.message}</span>
                      <span className="text-sm text-muted">{n.read ? '' : 'New, '}{fmtDateTime(n.created_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>No notifications</Empty>
            )}
          </div>
        )}
      </Load>
    </>
  )
}

// ---------- Own account ----------
export function Account() {
  const { setMe } = useSession()
  const ui = useUI()
  const [version, setVersion] = useState(0)
  return (
    <>
      <PageHeader title="Change password" text="Changing it signs you out on your other devices." />
      <Card className="max-w-md">
        <Form
          key={version}
          fields={[
            { name: 'current_password', label: 'Current password', type: 'password', required: true, full: true, autoComplete: 'current-password' },
            passwordField('new_password', 'New password'),
          ]}
          submit="Change password"
          onSubmit={async (v) => {
            setMe(await api.post('/auth/password', v))
            ui.toast('Password changed')
            setVersion((n) => n + 1)
          }}
        />
      </Card>
    </>
  )
}
