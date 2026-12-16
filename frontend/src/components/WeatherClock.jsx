import { useEffect, useState } from 'react'
import { miku } from '../api/miku.js'

function browserTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
}

function formatClock(date, timezone) {
  try {
    return {
      date: new Intl.DateTimeFormat('en', {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        timeZone: timezone,
      }).format(date),
      time: new Intl.DateTimeFormat('en', {
        hour: 'numeric',
        minute: '2-digit',
        timeZone: timezone,
      }).format(date),
    }
  } catch {
    return {
      date: new Intl.DateTimeFormat('en', { weekday: 'short', month: 'short', day: 'numeric' }).format(date),
      time: new Intl.DateTimeFormat('en', { hour: 'numeric', minute: '2-digit' }).format(date),
    }
  }
}

function placeLabel(place) {
  return [place.name, place.admin1, place.country].filter(Boolean).join(', ')
}

export default function WeatherClock({ weatherLocation, onLocationChange }) {
  const [weatherState, setWeatherState] = useState({ key: '', data: null, error: '' })
  const [clockNow, setClockNow] = useState(() => new Date())
  const [pickerOpen, setPickerOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [resultsQuery, setResultsQuery] = useState('')
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [searchErrorQuery, setSearchErrorQuery] = useState('')
  const [locating, setLocating] = useState(false)

  useEffect(() => {
    const timer = window.setInterval(() => setClockNow(new Date()), 30000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    const search = query.trim()
    if (search.length < 2) return undefined

    let active = true
    const timer = window.setTimeout(async () => {
      setSearching(true)
      setSearchError('')
      try {
        const places = await miku.searchLocations(search)
        if (active) {
          setResults(places)
          setResultsQuery(search)
        }
      } catch (error) {
        if (active) {
          setResults([])
          setSearchError(error.message)
          setSearchErrorQuery(search)
        }
      } finally {
        if (active) setSearching(false)
      }
    }, 350)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [query])

  const latitude = weatherLocation?.latitude
  const longitude = weatherLocation?.longitude
  const locationTimezone = weatherLocation?.timezone || 'auto'
  const locationKey = latitude == null || longitude == null
    ? ''
    : `${latitude}|${longitude}|${locationTimezone}`

  useEffect(() => {
    if (!locationKey) return undefined

    let active = true
    async function refreshWeather() {
      try {
        const current = await miku.currentWeather({
          latitude,
          longitude,
          timezone: locationTimezone,
        })
        if (active) {
          setWeatherState({ key: locationKey, data: current, error: '' })
        }
      } catch (error) {
        if (active) {
          setWeatherState({ key: locationKey, data: null, error: error.message })
        }
      }
    }

    refreshWeather()
    const timer = window.setInterval(refreshWeather, 10 * 60 * 1000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [latitude, longitude, locationTimezone, locationKey])

  function choosePlace(place) {
    onLocationChange({
      latitude: place.latitude,
      longitude: place.longitude,
      timezone: place.timezone || 'auto',
      label: placeLabel(place),
    })
    setQuery('')
    setResults([])
    setPickerOpen(false)
  }

  async function useMyLocation() {
    setSearchError('')
    if (!navigator.geolocation) {
      setSearchError('Location is unavailable in this browser. Search for a place instead.')
      setSearchErrorQuery(query.trim())
      return
    }

    setLocating(true)
    try {
      const position = await new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(resolve, reject, {
          enableHighAccuracy: false,
          timeout: 8000,
          maximumAge: 300000,
        })
      })
      onLocationChange({
        latitude: position.coords.latitude,
        longitude: position.coords.longitude,
        timezone: browserTimezone(),
        label: 'My location',
      })
      setPickerOpen(false)
    } catch (error) {
      setSearchError(
        error.code === 1
          ? 'Location permission was denied. Search for a place instead.'
          : 'Could not get your location. Try again or search for a place.',
      )
      setSearchErrorQuery(query.trim())
    } finally {
      setLocating(false)
    }
  }

  const timezone = weatherLocation?.timezone && weatherLocation.timezone !== 'auto'
    ? weatherLocation.timezone
    : browserTimezone()
  const clock = formatClock(clockNow, timezone)
  const weather = weatherState.key === locationKey ? weatherState.data : null
  const weatherError = weatherState.key === locationKey ? weatherState.error : ''
  const observedTime = weather?.observed_at?.split('T')[1]
  const visibleResults = resultsQuery === query.trim() ? results : []
  const visibleSearchError = searchErrorQuery === query.trim() ? searchError : ''

  return (
    <div className="weather-clock">
      <div className="weather-clock-summary">
        <span className="weather-clock-place">{weatherLocation?.label || 'Choose a place'}</span>
        <strong className="weather-clock-temperature" aria-live="polite">
          {weather ? `${weather.temperature_c}°C` : weatherError ? 'Unavailable' : '—°C'}
        </strong>
        {weather && <span className="weather-clock-live">Live</span>}
        <time dateTime={clockNow.toISOString()}>{clock.date} · {clock.time}</time>
        <button
          type="button"
          className="weather-location-toggle"
          onClick={() => setPickerOpen((open) => !open)}
          aria-expanded={pickerOpen}
          aria-label={pickerOpen ? 'Close weather location picker' : 'Change weather location'}
        >
          {pickerOpen ? 'Close' : weatherLocation ? 'Change place' : 'Set place'}
        </button>
      </div>
      {weather && observedTime && (
        <span className="weather-clock-observed">Open-Meteo · observed {observedTime}</span>
      )}
      {!weatherLocation && <span className="weather-clock-hint">Choose your location for live temperature</span>}
      {weatherError && <span className="weather-clock-error" role="status">{weatherError}</span>}

      {pickerOpen && (
        <div className="weather-location-picker">
          <button type="button" className="secondary weather-use-location" onClick={useMyLocation} disabled={locating}>
            {locating ? 'Getting location...' : 'Use my location'}
          </button>
          <label htmlFor="weather-place-search">Or search for a city</label>
          <input
            id="weather-place-search"
            value={query}
            onChange={(event) => {
              const value = event.target.value
              setQuery(value)
              setSearching(value.trim().length >= 2)
              setSearchError('')
            }}
            placeholder="Type at least 2 letters"
            autoComplete="off"
          />
          {searching && <span className="muted small" role="status">Searching places...</span>}
          {visibleResults.length > 0 && (
            <ul className="weather-place-results">
              {visibleResults.map((place) => (
                <li key={`${place.latitude}-${place.longitude}`}>
                  <button type="button" onClick={() => choosePlace(place)}>
                    {placeLabel(place)}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {query.trim().length >= 2 && !searching && !visibleSearchError && visibleResults.length === 0 && (
            <span className="muted small">No matching places found.</span>
          )}
          {visibleSearchError && <span className="weather-clock-error" role="alert">{visibleSearchError}</span>}
        </div>
      )}
    </div>
  )
}
