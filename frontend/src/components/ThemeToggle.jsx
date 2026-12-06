export default function ThemeToggle({ theme, onToggle, iconOnly = false }) {
  const nextTheme = theme === 'dark' ? 'light' : 'dark'

  return (
    <button
      className={'theme-toggle' + (iconOnly ? ' theme-toggle-icon-only' : '')}
      type="button"
      aria-label={`Switch to ${nextTheme} mode`}
      title={`Switch to ${nextTheme} mode`}
      onClick={onToggle}
    >
      <span className="theme-toggle-icon" aria-hidden="true">{theme === 'dark' ? '\u2600' : '\u263E'}</span>
      {!iconOnly && <span className="theme-toggle-label">{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>}
    </button>
  )
}
