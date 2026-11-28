import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Health } from '../api/types'

export function useHealth(): { health: Health | null; offline: boolean } {
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    let cancelled = false

    async function check() {
      try {
        const next = await api.health()
        if (!cancelled) {
          setHealth(next)
          setOffline(false)
        }
      } catch {
        if (!cancelled) setOffline(true)
      }
    }

    void check()
    const interval = window.setInterval(() => void check(), 30_000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
    }
  }, [])

  return { health, offline }
}
