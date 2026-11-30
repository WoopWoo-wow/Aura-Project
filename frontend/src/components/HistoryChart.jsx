import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

// Replaces the plain table: sleep hours and sleep debt over the last 7 check-ins.
export default function HistoryChart({ history }) {
  if (!history || history.length === 0) {
    return (
      <div className="card">
        <h3>Last 7 days</h3>
        <p className="muted">No check-ins yet.</p>
      </div>
    )
  }

  const data = history.map((h) => ({
    day: String(h.log_date).slice(5), // MM-DD
    sleep: Number(h.hours_slept),
    debt: Number(h.calculated_sleep_debt),
  }))

  return (
    <div className="card">
      <h3>Last 7 days</h3>
      <div className="chart-box">
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" />
            <XAxis dataKey="day" stroke="#94a3b8" fontSize={12} />
            <YAxis stroke="#94a3b8" fontSize={12} />
            <Tooltip contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8 }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Line type="monotone" dataKey="sleep" name="Sleep (h)" stroke="#6ee7b7" strokeWidth={2} dot={{ r: 3 }} />
            <Line type="monotone" dataKey="debt" name="Sleep debt (h)" stroke="#f43f5e" strokeWidth={2} dot={{ r: 3 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
