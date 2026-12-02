import { useId, useState } from 'react'

const snap = (n, step) => Number((Math.round(n / step) * step).toFixed(2))

// Typed number input with hard limits and +/- steppers (replaces the old sliders).
export default function NumberField({ label, unit, value, min, max, step = 1, onChange, signed = false }) {
  const id = useId()
  const [draft, setDraft] = useState(null) // what the user is typing right now
  const shown = draft ?? String(value)
  const parsed = parseFloat(shown)
  const outOfRange = draft !== null && (!Number.isFinite(parsed) || parsed < min || parsed > max)
  const clamp = (n) => Math.min(max, Math.max(min, n))

  function handleChange(e) {
    const text = e.target.value
    setDraft(text)
    const n = parseFloat(text)
    if (Number.isFinite(n)) onChange(clamp(snap(n, step)))
  }

  function commit() {
    setDraft(null)
  }

  function bump(dir) {
    setDraft(null)
    onChange(clamp(snap(value + dir * step, step)))
  }

  const fmt = (n) => (signed && n > 0 ? '+' + n : String(n))

  return (
    <div className={'d-field' + (outOfRange ? ' d-field-bad' : '')}>
      <label htmlFor={id} className="d-field-label">
        {label}
      </label>
      <div className="d-stepper">
        <button type="button" aria-label={'Decrease ' + label} onClick={() => bump(-1)} disabled={value <= min}>
          −
        </button>
        <input
          id={id}
          type="number"
          inputMode="decimal"
          min={min}
          max={max}
          step={step}
          value={shown}
          onChange={handleChange}
          onBlur={commit}
        />
        <span className="d-unit">{unit}</span>
        <button type="button" aria-label={'Increase ' + label} onClick={() => bump(1)} disabled={value >= max}>
          +
        </button>
      </div>
      <span className="d-field-hint">
        {outOfRange ? `Allowed range: ${fmt(min)} to ${fmt(max)}${unit ? ' ' + unit : ''}` : `${fmt(min)} to ${fmt(max)}${unit ? ' ' + unit : ''}`}
      </span>
    </div>
  )
}
