import { useEffect, useState } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import ProtectedRoute from './components/ProtectedRoute.jsx'
import LoginPage from './pages/LoginPage.jsx'
import RegisterPage from './pages/RegisterPage.jsx'
import DashboardPage from './pages/MikuDashboardPage.jsx'

export default function App() {
  const [theme, setTheme] = useState(() => (
    localStorage.getItem('aura-theme') === 'light' ? 'light' : 'dark'
  ))

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('aura-theme', theme)
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      'content',
      theme === 'light' ? '#eee6d4' : '#0c0a14',
    )
  }, [theme])

  function toggleTheme() {
    setTheme((current) => current === 'dark' ? 'light' : 'dark')
  }

  return (
    <Routes>
      <Route path="/login" element={<LoginPage theme={theme} onToggleTheme={toggleTheme} />} />
      <Route path="/register" element={<RegisterPage theme={theme} onToggleTheme={toggleTheme} />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <DashboardPage theme={theme} onToggleTheme={toggleTheme} />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
