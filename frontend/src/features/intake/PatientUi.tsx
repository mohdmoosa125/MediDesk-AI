/** Large, simple building blocks for patient-facing screens (touch targets ≥ 48 px). */
import { createContext, useContext, useEffect, useRef } from 'react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'

/**
 * Level of the step heading. On the kiosk and phone the step heading is the page's main heading
 * (h1). Staff-assisted intake sits under the staff page's own h1, so it provides 2.
 */
const HeadingLevelContext = createContext<1 | 2>(1)

export function StepHeadingLevel({ value, children }: { value: 1 | 2; children: ReactNode }) {
  return <HeadingLevelContext.Provider value={value}>{children}</HeadingLevelContext.Provider>
}

type Tone = 'primary' | 'secondary' | 'quiet'

const tones: Record<Tone, string> = {
  primary: 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-600/50',
  secondary:
    'border-2 border-border-strong bg-surface-raised text-ink hover:border-brand-600 disabled:border-border disabled:text-ink-muted',
  quiet:
    'border-2 border-border-strong bg-surface-raised text-ink hover:border-brand-600 aria-pressed:border-brand-600 aria-pressed:bg-brand-50 aria-pressed:font-semibold',
}

export function PatientButton({
  tone = 'primary',
  busy = false,
  className = '',
  disabled,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex min-h-12 items-center justify-center gap-2 rounded-lg px-5 py-2 font-semibold disabled:cursor-not-allowed ${tones[tone]} ${className}`}
    >
      {/* A chosen toggle shows a tick, not only a colour change (WCAG 1.4.1). */}
      {(rest['aria-pressed'] === true || rest['aria-pressed'] === 'true') && (
        <span aria-hidden="true">✓</span>
      )}
      {children}
    </button>
  )
}

/** Step heading that receives focus when the step appears, so screen readers announce it. */
export function StepHeading({
  children,
  id,
  className = '',
}: {
  children: ReactNode
  id?: string
  className?: string
}) {
  const ref = useRef<HTMLHeadingElement>(null)
  const level = useContext(HeadingLevelContext)
  useEffect(() => {
    ref.current?.focus()
  }, [])
  const Heading = level === 1 ? 'h1' : 'h2'
  return (
    <Heading
      ref={ref}
      id={id}
      tabIndex={-1}
      className={`text-[1.35em] leading-snug font-semibold outline-none ${className}`}
    >
      {children}
    </Heading>
  )
}

export function DemoBanner({ children }: { children: ReactNode }) {
  return (
    <div className="bg-warn-fg px-4 py-2 text-center text-[0.8em] font-bold tracking-wide text-white">
      {children}
    </div>
  )
}

export function InfoStrip({
  tone = 'info',
  children,
}: {
  tone?: 'info' | 'warn'
  children: ReactNode
}) {
  const classes =
    tone === 'warn'
      ? 'border-warn-fg/40 bg-warn-bg text-warn-fg'
      : 'border-info-fg/30 bg-info-bg text-info-fg'
  return <p className={`rounded-lg border px-4 py-2 text-[0.8em] ${classes}`}>{children}</p>
}

export function PatientAlert({ children }: { children: ReactNode }) {
  return (
    <div
      role="alert"
      className="rounded-lg border-2 border-danger-fg/40 bg-danger-bg px-4 py-3 font-medium text-danger-fg"
    >
      {children}
    </div>
  )
}
