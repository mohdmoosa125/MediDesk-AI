import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { facilityApi } from '../admin/api'

/** QR image (data URL) for `text`. undefined while drawing, null if it could not be drawn. */
export function useQrDataUrl(text: string | null): string | null | undefined {
  const [result, setResult] = useState<{ text: string; url: string | null } | null>(null)

  useEffect(() => {
    if (!text) return
    let active = true
    QRCode.toDataURL(text, { errorCorrectionLevel: 'M', margin: 1, width: 240 }).then(
      (url) => active && setResult({ text, url }),
      () => active && setResult({ text, url: null }),
    )
    return () => {
      active = false
    }
  }, [text])

  if (!text) return null
  return result && result.text === text ? result.url : undefined
}

/**
 * Base address for patient QR links. Patient phones cannot open "localhost", so the
 * server's PUBLIC_BASE_URL (a hospital-Wi-Fi-reachable address) wins when it is set.
 */
export function usePublicBaseUrl(): string {
  const [base, setBase] = useState<string | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    facilityApi
      .get(controller.signal)
      .then((facility) => setBase(facility.public_base_url || null))
      .catch(() => undefined)
    return () => controller.abort()
  }, [])
  return base ?? window.location.origin
}

export function intakeLink(linkPath: string, base: string = window.location.origin): string {
  const trimmed = base.replace(/\/+$/, '')
  return `${trimmed}${linkPath.startsWith('/') ? '' : '/'}${linkPath}`
}

/** True when a QR link points at this computer only (patient phones cannot open it). */
export function isLocalOnly(link: string): boolean {
  try {
    const host = new URL(link).hostname
    return host === 'localhost' || host === '127.0.0.1' || host === '::1'
  } catch {
    return false
  }
}
