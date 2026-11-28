import { useEffect, useState } from 'react'
import { healthApi } from '../../lib/api'

/**
 * Demo-mode flag for patient start screens (before any intake session exists).
 * Defaults to true until the API confirms demo mode is off, like the staff shell does.
 */
export function useDemoMode(): boolean {
  const [demo, setDemo] = useState(true)
  useEffect(() => {
    let active = true
    healthApi
      .liveness()
      .then((health) => {
        if (active) setDemo(health.demo_mode)
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [])
  return demo
}
