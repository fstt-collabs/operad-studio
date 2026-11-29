import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api/client'
import type { Health } from '../api/types'

export function useHealth(): { health: Health | null; offline: boolean } {
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const wasOffline = useRef(false)

  useEffect(() => {
    let cancelled = false

    async function check() {
      try {
        const next = await api.health()
        if (!cancelled) {
          setHealth(next)
          setOffline(false)
          if (wasOffline.current) {
            wasOffline.current = false
            toast.dismiss('api-offline')
          }
        }
      } catch {
        if (!cancelled && !wasOffline.current) {
          wasOffline.current = true
          setOffline(true)
          toast.error('The API is offline. Changes cannot be saved.', { id: 'api-offline' })
        }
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
