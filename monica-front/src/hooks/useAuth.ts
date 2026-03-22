import { useState, useEffect, useCallback } from 'react'
import { api } from '../services/api'

export function useAuth() {
  const [isLoggedIn, setIsLoggedIn] = useState(false)
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    api.getSettings()
      .then(() => setIsLoggedIn(true))
      .catch(() => setIsLoggedIn(false))
      .finally(() => setChecking(false))
  }, [])

  useEffect(() => {
    const handler = () => setIsLoggedIn(false)
    window.addEventListener('auth:expired', handler)
    return () => window.removeEventListener('auth:expired', handler)
  }, [])

  const login = useCallback(async (inviteCode: string) => {
    await api.login(inviteCode)
    setIsLoggedIn(true)
  }, [])

  const logout = useCallback(async () => {
    await api.logout()
    setIsLoggedIn(false)
  }, [])

  return { isLoggedIn, checking, login, logout }
}
