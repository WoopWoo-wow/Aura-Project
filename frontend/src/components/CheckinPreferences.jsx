export default function CheckinPreferences({ settings, onChange, disabled }) {
  return (
    <section className="checkin-preferences" aria-labelledby="checkin-preferences-heading">
      <h4 id="checkin-preferences-heading">Your sleep preferences</h4>
      <p className="muted small">Set your daily sleep goal and the study habit you want to work on.</p>

      <label className="slider">
        <span>
          Daily sleep target: <strong>{Number(settings.target_sleep_hours).toFixed(1)} hours</strong>
        </span>
        <input
          type="range"
          min="6"
          max="10"
          step="0.5"
          value={settings.target_sleep_hours}
          onChange={(e) => onChange('target_sleep_hours', e.target.value)}
          disabled={disabled}
        />
      </label>

      <label>
        Your worst study habit
        <select
          value={settings.worst_habit}
          onChange={(e) => onChange('worst_habit', e.target.value)}
          disabled={disabled}
        >
          <option value="all-nighters">Last-minute all-nighters</option>
          <option value="caffeine">Replacing sleep with coffee</option>
          <option value="scrolling">Scrolling in bed until 3 AM</option>
        </select>
      </label>
    </section>
  )
}
