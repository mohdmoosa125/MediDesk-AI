import type { InputHTMLAttributes, Ref } from 'react'
import { inputClass } from '../../components/ui'
import { normalizeRecovery, normalizeTotp } from './mfa'

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type'> & {
  value: string
  onValueChange: (value: string) => void
  /** "totp" = 6 digits from the app; "recovery" = an XXXX-XXXX recovery code. */
  kind?: 'totp' | 'recovery'
  inputRef?: Ref<HTMLInputElement>
}

/** Code box for the authenticator app (numeric keypad, OS one-time-code autofill). */
export function OneTimeCodeInput({
  value,
  onValueChange,
  kind = 'totp',
  inputRef,
  className = '',
  ...rest
}: Props) {
  const totp = kind === 'totp'
  return (
    <input
      {...rest}
      ref={inputRef}
      type="text"
      inputMode={totp ? 'numeric' : 'text'}
      pattern={totp ? '[0-9]*' : undefined}
      autoComplete={totp ? 'one-time-code' : 'off'}
      autoCapitalize={totp ? undefined : 'characters'}
      spellCheck={false}
      maxLength={totp ? 6 : 9}
      placeholder={totp ? '123456' : 'XXXX-XXXX'}
      value={value}
      onChange={(event) =>
        onValueChange(totp ? normalizeTotp(event.target.value) : normalizeRecovery(event.target.value))
      }
      className={`${inputClass} font-mono tracking-widest ${className}`}
    />
  )
}
