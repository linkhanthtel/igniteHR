import { useState } from 'react'
import { api, fmtDateTime, timeAgo, useApi } from '../lib'
import { useMe } from '../session'
import { Avatar, Badge, Button, Empty, Load, PageHeader, TextLink, useUI } from '../ui'

const PAGE = 10

function Post({ post: a, onEdit, onRemove }) {
  const [open, setOpen] = useState(false)
  const long = a.body.length > 400 || a.body.split('\n').length > 5
  return (
    <article className="card p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <Avatar name={a.author.name} />
        <div className="min-w-0 flex-1 leading-snug">
          <TextLink to={`/people/${a.author.id}`} className="break-words">{a.author.name}</TextLink>
          <p className="text-sm text-muted">
            {a.author.job_title}, <time dateTime={a.created_at} title={fmtDateTime(a.created_at)}>{timeAgo(a.created_at)}</time>
          </p>
        </div>
        {a.pinned && <Badge tone="info">Pinned</Badge>}
      </div>
      <h2 className="mt-4 text-lg font-semibold break-words">{a.title}</h2>
      <p className={`mt-1 break-words whitespace-pre-line ${long && !open ? 'line-clamp-4' : ''}`}>{a.body}</p>
      {long && (
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-1 py-1 font-medium text-accent hover:underline">
          {open ? 'Show less' : 'Read more'}
        </button>
      )}
      {onEdit && (
        <div className="mt-3 flex gap-4 text-sm text-muted">
          <button type="button" className="py-1 hover:text-ink hover:underline" onClick={onEdit}>Edit</button>
          <button type="button" className="py-1 hover:text-bad hover:underline" onClick={onRemove}>Delete</button>
        </div>
      )}
    </article>
  )
}

export default function Announcements() {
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
  const [limit, setLimit] = useState(PAGE)
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Announcements" />
      <Load from={list}>
        {(posts) => (
          <div className="space-y-4">
            {me.isAdmin && (
              <div className="card flex items-center gap-3 p-4">
                <Avatar name={me.name} />
                <button
                  type="button" onClick={() => edit()}
                  className="min-h-10 min-w-0 flex-1 rounded-full border border-line bg-canvas px-4 text-left text-muted transition-colors hover:border-accent hover:text-ink"
                >
                  Share news with everyone
                </button>
              </div>
            )}
            {posts.slice(0, limit).map((a) => (
              <Post key={a.id} post={a} onEdit={me.isAdmin && (() => edit(a))} onRemove={() => remove(a)} />
            ))}
            {!posts.length && <div className="card"><Empty>No announcements yet</Empty></div>}
            {posts.length > limit && <Button className="w-full" onClick={() => setLimit(limit + PAGE)}>Show older posts</Button>}
          </div>
        )}
      </Load>
    </div>
  )
}
