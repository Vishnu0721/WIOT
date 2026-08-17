import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { MetricKind, type MetricSample } from '@/domain/types'

interface MetricHistoryChartProps {
  samples: MetricSample[]
}

interface ChartPoint {
  time: string
  cpu: number
  memory: number
  latency: number
}

function toChartPoints(samples: MetricSample[]): ChartPoint[] {
  const byTime = new Map<string, ChartPoint>()

  for (const sample of samples) {
    const time = new Date(sample.recordedAt).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    })
    const point = byTime.get(sample.recordedAt) ?? {
      time,
      cpu: 0,
      memory: 0,
      latency: 0,
    }

    if (sample.kind === MetricKind.Cpu) point.cpu = sample.value
    if (sample.kind === MetricKind.Memory) point.memory = sample.value
    if (sample.kind === MetricKind.NetworkLatency) point.latency = sample.value

    byTime.set(sample.recordedAt, point)
  }

  return Array.from(byTime.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([, point]) => point)
}

export function MetricHistoryChart({ samples }: MetricHistoryChartProps) {
  const data = toChartPoints(samples)

  if (data.length === 0) {
    return (
      <div className="state-block" role="status">
        No metric history available.
      </div>
    )
  }

  return (
    <div className="chart-wrap">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#dbe3ef" strokeDasharray="3 3" />
          <XAxis dataKey="time" tick={{ fill: '#64748b', fontSize: 11 }} />
          <YAxis tick={{ fill: '#64748b', fontSize: 11 }} />
          <Tooltip />
          <Legend />
          <Line
            type="monotone"
            dataKey="cpu"
            name="CPU %"
            stroke="#2563eb"
            strokeWidth={2}
            dot={false}
          />
          <Line
            type="monotone"
            dataKey="memory"
            name="Memory %"
            stroke="#64748b"
            strokeWidth={2}
            dot={false}
          />
          <Line
            type="monotone"
            dataKey="latency"
            name="Latency ms"
            stroke="#514ff0"
            strokeWidth={2}
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
