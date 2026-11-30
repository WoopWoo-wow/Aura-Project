import { useState } from 'react'
import { miku } from '../api/miku.js'

// "What Miku knows": the trained-model facts she was given (from miku_knowledge.json).
export default function MikuKnowledge() {
  const [open, setOpen] = useState(false)
  const [k, setK] = useState(null)
  const [error, setError] = useState('')

  async function toggle() {
    const next = !open
    setOpen(next)
    if (next && !k) {
      try {
        setK(await miku.knowledge())
      } catch (err) {
        setError(err.message)
      }
    }
  }

  const importance = k ? Object.entries(k.feature_importance || {}) : []
  const maxImp = importance.length ? Math.max(...importance.map(([, v]) => v)) : 1

  return (
    <div className="miku-section">
      <button type="button" className="secondary" onClick={toggle}>
        {open ? 'Hide' : 'What Miku knows about her models'}
      </button>
      {open && error && <p className="error">{error}</p>}
      {open && !k && !error && <p className="muted small">Loading...</p>}
      {open && k && (
        <div className="knowledge">
          <p className="small">
            Deployed: <strong>{k.deployed_model}</strong>
            {k.rows ? ` · trained on ${k.rows} rows` : ''}
            {k.test_accuracy != null ? ` · test accuracy ${Math.round(k.test_accuracy * 100)}%` : ''}
          </p>

          {k.cv_results?.length > 0 && (
            <table>
              <thead>
                <tr>
                  <th>Model ({k.cv_folds}-fold CV)</th>
                  <th>Accuracy</th>
                  <th>F1</th>
                </tr>
              </thead>
              <tbody>
                {k.cv_results.map((r) => (
                  <tr key={r.model}>
                    <td>{r.model}</td>
                    <td>{r.accuracy.toFixed(2)}</td>
                    <td>{r.f1.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {importance.length > 0 && <h3 className="miku-h">What drives the prediction</h3>}
          {importance.map(([name, v]) => (
            <div key={name} className="bar-row">
              <div className="row-between small">
                <span>{name.replace('_', ' ')}</span>
                <span>{Math.round(v * 100)}%</span>
              </div>
              <div className="bar">
                <div className="bar-fill fill-high" style={{ width: (v / maxImp) * 100 + '%' }} />
              </div>
            </div>
          ))}

          <h3 className="miku-h">Honest limits</h3>
          <ul className="small muted">
            {(k.honest_notes || []).map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
