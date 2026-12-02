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
            <CartesianGrid stroke="rgba(233, 225, 255, 0.1)" strokeDasharray="3 5" />
            <XAxis dataKey="day" stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
            <YAxis stroke="#a7a0b7" fontSize={11} tickLine={false} axisLine={false} />
            <Tooltip
              contentStyle={{ background: '#201b2d', border: '1px solid rgba(233, 225, 255, 0.14)', borderRadius: 12, color: '#f5f2ff' }}
            />
            <Legend wrapperStyle={{ fontSize: 11, color: '#a7a0b7' }} />
            <Line type="monotone" dataKey="sleep" name="Sleep (h)" stroke="#c4f277" strokeWidth={2.5} dot={{ r: 3, fill: '#c4f277', strokeWidth: 0 }} activeDot={{ r: 5 }} />
            <Line type="monotone" dataKey="debt" name="Sleep debt (h)" stroke="#ff83b7" strokeWidth={2.5} dot={{ r: 3, fill: '#ff83b7', strokeWidth: 0 }} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
