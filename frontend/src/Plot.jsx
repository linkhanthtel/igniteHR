/* The Recharts part of a chart. Loaded on demand by charts.jsx to keep other pages light. */
import {
  Bar, BarChart, BarStack, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

const TICK = { fill: 'var(--color-muted)', fontSize: 13 }

function Readout({ active, payload, label, series, format }) {
  if (!active || !payload?.length) return null
  const row = payload[0].payload
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 shadow-md">
      <p className="mb-1 text-sm text-muted">{row.fullLabel ?? label}</p>
      {series.map((s) => (
        <p key={s.key} className="flex items-center gap-2">
          <span className="h-0.5 w-3 shrink-0" style={{ background: s.color }} />
          <strong className="font-semibold tabular-nums">{format(row[s.key])}</strong>
          <span className="text-sm text-muted">{s.name}</span>
        </p>
      ))}
    </div>
  )
}

export default function Plot({ kind, data, series, format, axisFormat, whole }) {
  const Root = kind === 'line' ? LineChart : BarChart
  const bars = series.map((s) => (
    <Bar
      key={s.key} dataKey={s.key} name={s.name} fill={s.color} maxBarSize={24} isAnimationActive={false}
      radius={kind === 'stacked' ? 0 : [4, 4, 0, 0]}
      {...(kind === 'stacked' && { stroke: 'var(--color-surface)', strokeWidth: 1 })}
    />
  ))
  return (
    <ResponsiveContainer width="100%" height="100%">
      <Root data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barGap={2}>
        <CartesianGrid vertical={false} stroke="var(--color-line)" />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: 'var(--color-line)' }} interval="equidistantPreserveStart" minTickGap={4} />
        <YAxis tick={TICK} tickLine={false} axisLine={false} width="auto" allowDecimals={!whole} tickFormatter={axisFormat} />
        <Tooltip
          isAnimationActive={false}
          cursor={kind === 'line' ? { stroke: 'var(--color-muted)' } : { fill: 'var(--color-canvas)' }}
          content={<Readout series={series} format={format} />}
        />
        {kind === 'line'
          ? series.map((s) => (
              <Line
                key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} isAnimationActive={false}
                dot={{ r: 4, fill: s.color, stroke: 'var(--color-surface)', strokeWidth: 2 }} activeDot={{ r: 6 }}
              />
            ))
          : kind === 'stacked' ? <BarStack radius={[4, 4, 0, 0]}>{bars}</BarStack> : bars}
      </Root>
    </ResponsiveContainer>
  )
}
