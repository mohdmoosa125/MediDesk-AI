/** Small shared UI kit. Use these instead of one-off styles so every screen looks the same. */
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { useId } from 'react'
import { useDocumentTitle } from './useDocumentTitle'

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost'

const variants: Record<Variant, string> = {
  primary: 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-600/60',
  secondary:
    'border border-border bg-surface-raised text-ink hover:bg-surface disabled:text-ink-muted',
  danger: 'bg-danger-fg text-white hover:opacity-90 disabled:opacity-60',
  ghost: 'text-ink-muted hover:bg-surface hover:text-ink disabled:opacity-60',
}

export function Button({
  variant = 'primary',
  loading = false,
  size = 'md',
  children,
  className = '',
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  loading?: boolean
  size?: 'md' | 'lg'
}) {
  const sizing = size === 'lg' ? 'px-5 py-3 text-base' : 'px-3.5 py-2 text-sm'
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`inline-flex items-center justify-center gap-2 rounded-md font-medium ${sizing} ${variants[variant]} disabled:cursor-not-allowed ${className}`}
    >
      {loading && (
        <span
          aria-hidden="true"
          className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent"
        />
      )}
      {children}
    </button>
  )
}

export function Card({
  title,
  actions,
  children,
  className = '',
}: {
  title?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section
      className={`rounded-card border border-border bg-surface-raised p-4 shadow-card ${className}`}
    >
      {(title || actions) && (
        <div className="mb-3 flex items-center justify-between gap-3">
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function PageHeader({
  title,
  description,
  actions,
  documentTitle,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  /** Browser tab title; defaults to `title` when it is plain text. */
  documentTitle?: string
}) {
  useDocumentTitle(documentTitle ?? (typeof title === 'string' ? title : null))
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-ink-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  )
}

/** Label + control + hint + error, wired for screen readers. Render the control via children(id). */
export function Field({
  label,
  hint,
  error,
  required,
  children,
}: {
  label: ReactNode
  hint?: ReactNode
  error?: string | null
  required?: boolean
  children: (props: { id: string; 'aria-describedby'?: string; 'aria-invalid'?: boolean }) => ReactNode
}) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : undefined
  const errorId = error ? `${id}-error` : undefined
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
        {required && (
          <span className="text-danger-fg" aria-hidden="true">
            {' '}
            *
          </span>
        )}
      </label>
      {children({ id, 'aria-describedby': describedBy, 'aria-invalid': error ? true : undefined })}
      {hint && (
        <p id={hintId} className="text-xs text-ink-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="text-xs font-medium text-danger-fg">
          {error}
        </p>
      )}
    </div>
  )
}

/**
 * Horizontal scroll area for wide tables on small screens. Keyboard users can focus and scroll it
 * (WCAG 2.1.1, axe scrollable-region-focusable); `relative` keeps visually hidden text inside it
 * so the page itself never scrolls sideways (WCAG 1.4.10).
 */
export function TableScroll({
  label,
  className = '',
  children,
}: {
  label: string
  className?: string
  children: ReactNode
}) {
  return (
    <div
      role="region"
      aria-label={label}
      tabIndex={0}
      className={`relative overflow-x-auto ${className}`}
    >
      {children}
    </div>
  )
}

export const inputClass =
  'block w-full rounded-md border border-border-strong bg-surface-raised px-3 py-2 text-sm text-ink placeholder:text-ink-muted aria-[invalid=true]:border-danger-fg'

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <p role="status" className="py-6 text-sm text-ink-muted">
      {label}
    </p>
  )
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-card border border-dashed border-border bg-surface-raised p-8 text-center">
      <p className="text-base font-semibold">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-sm text-ink-muted">{children}</div>}
    </div>
  )
}

export function ErrorBanner({
  message,
  requestId,
  onRetry,
  title = 'Something went wrong',
}: {
  message: string
  requestId?: string
  onRetry?: () => void
  title?: string
}) {
  return (
    <div
      role="alert"
      className="rounded-card border border-danger-fg/30 bg-danger-bg p-4 text-sm text-danger-fg"
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1">{message}</p>
      {requestId && <p className="mt-1 text-xs opacity-80">Reference: {requestId}</p>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-md bg-danger-fg px-3 py-1.5 text-sm font-medium text-white"
        >
          Try again
        </button>
      )}
    </div>
  )
}

export function Notice({
  tone = 'info',
  children,
}: {
  tone?: 'info' | 'warn' | 'ok'
  children: ReactNode
}) {
  const tones = {
    info: 'bg-info-bg text-info-fg border-info-fg/30',
    warn: 'bg-warn-bg text-warn-fg border-warn-fg/30',
    ok: 'bg-ok-bg text-ok-fg border-ok-fg/30',
  }
  return <div className={`rounded-card border p-3 text-sm ${tones[tone]}`}>{children}</div>
}
