import { lazy, Suspense, useState } from 'react'
import { Button, Card, Table } from './ui'

const Plot = lazy(() => import('./Plot'))

const COLORS = ['var(--color-chart-1)', 'var(--color-chart-2)', 'var(--color-chart-3)']
export const REST = 'var(--color-chart-rest)'

/**
 * A chart that works for everyone: a plain sentence with the main point, a legend, values on hover,
 * tap or arrow keys, and the same numbers as a table.
 *
 * kind: 'columns' | 'stacked' | 'line'
 * data: [{ label, fullLabel, ...values }]    series: [{ key, name, color? }]
 * whole: values are counts, so the axis has no decimals
 */
export function Chart({ title, summary, kind = 'columns', data, series, format = String, axisFormat = format, whole, rowHeading = 'Month', empty = 'No data for this period' }) {
  const [table, setTable] = useState(false)
  const coloured = series.map((s, i) => ({ ...s, color: s.color ?? COLORS[i] }))
  const hasData = data.some((d) => series.some((s) => Number(d[s.key]) > 0))
  const show = (v) => (v == null ? '' : format(v))
  return (
    <Card
      title={title}
      action={hasData && <Button small aria-pressed={table} onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show table'}</Button>}
    >
      {!hasData ? (
        <p className="py-6 text-center text-muted">{empty}</p>
      ) : (
        <>
          {summary && <p className="mb-3">{summary}</p>}
          {table ? (
            <div className="-mx-4 -mb-4 border-t border-line">
              <Table
                rows={data} rowKey={(d) => d.fullLabel ?? d.label}
                columns={[
                  [rowHeading, (d) => d.fullLabel ?? d.label],
                  ...coloured.map((s) => [s.name, (d) => show(d[s.key]), 'right']),
                ]}
              />
            </div>
          ) : (
            <figure aria-label={`Chart: ${title}. ${summary ?? ''}`}>
              {coloured.length > 1 && (
                <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                  {coloured.map((s) => (
                    <li key={s.key} className="flex items-center gap-1.5">
                      <span className="size-3 rounded-sm" style={{ background: s.color }} />
                      {s.name}
                    </li>
                  ))}
                </ul>
              )}
              <div className="h-56">
                <Suspense fallback={null}>
                  <Plot kind={kind} data={data} series={coloured} format={show} axisFormat={axisFormat} whole={whole} />
                </Suspense>
              </div>
            </figure>
          )}
        </>
      )}
    </Card>
  )
}

/** One bar per leave type: used, waiting for approval, and left. */
export function LeaveBars({ balances }) {
  const rows = balances.filter((b) => b.remaining !== null)
  const parts = [['used', 'Used', COLORS[0]], ['pending', 'Waiting for approval', COLORS[1]], ['remaining', 'Left', 'var(--color-line)']]
  const shown = parts.filter(([key]) => key !== 'pending' || rows.some((b) => b.pending > 0))
  return (
    <>
      <ul className="space-y-3">
        {rows.map((b) => {
          const total = Math.max(0, b.used) + Math.max(0, b.pending) + Math.max(0, b.remaining)
          return (
            <li key={b.leave_type_id}>
              <div className="mb-1 flex flex-wrap justify-between gap-x-4">
                <span>{b.name}</span>
                <span className="text-muted tabular-nums">{b.remaining} of {total} days left</span>
              </div>
              <div className="flex h-2 gap-0.5 overflow-hidden rounded-full" aria-hidden="true">
                {parts.map(([key, name, color]) => b[key] > 0 && (
                  <span key={key} title={`${name}: ${b[key]}`} style={{ background: color, flexGrow: b[key], flexBasis: 0 }} />
                ))}
              </div>
            </li>
          )
        })}
      </ul>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        {shown.map(([key, name, color]) => (
          <li key={key} className="flex items-center gap-1.5">
            <span className="size-3 rounded-sm" style={{ background: color }} />{name}
          </li>
        ))}
      </ul>
    </>
  )
}
