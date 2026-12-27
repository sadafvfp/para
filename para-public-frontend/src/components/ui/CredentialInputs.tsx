import { useState, type InputHTMLAttributes } from 'react'

import { useI18n } from '../../i18n/LanguageContext'
import {
  containsPersianScript,
  sanitizeUsernameInput,
  stripPersianScript,
} from '../../utils/scriptInput'
import { IconEye, IconEyeOff } from './Icons'

type UsernameInputProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'> & {
  value: string
  onChange: (value: string) => void
  onPersianScript?: (detected: boolean) => void
}

export function UsernameInput({
  value,
  onChange,
  onPersianScript,
  className = '',
  ...rest
}: UsernameInputProps) {
  const { dir } = useI18n()
  return (
    <input
      {...rest}
      type="text"
      dir={value ? 'ltr' : dir}
      lang="en"
      autoCapitalize="none"
      autoCorrect="off"
      spellCheck={false}
      className={`form-input ${className}`.trim()}
      value={value}
      onChange={(e) => {
        const raw = e.target.value
        onPersianScript?.(containsPersianScript(raw))
        onChange(sanitizeUsernameInput(raw))
      }}
    />
  )
}

type PasswordInputProps = Omit<
  InputHTMLAttributes<HTMLInputElement>,
  'type' | 'value' | 'onChange'
> & {
  value: string
  onChange: (value: string) => void
  onPersianScript?: (detected: boolean) => void
}

export function PasswordInput({
  value,
  onChange,
  onPersianScript,
  className = '',
  ...rest
}: PasswordInputProps) {
  const { dir, t } = useI18n()
  const [visible, setVisible] = useState(false)

  return (
    <div className="password-wrap">
      <input
        {...rest}
        type={visible ? 'text' : 'password'}
        dir={value ? 'ltr' : dir}
        lang="en"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        className={`form-input ${className}`.trim()}
        value={value}
        onChange={(e) => {
          const raw = e.target.value
          onPersianScript?.(containsPersianScript(raw))
          onChange(stripPersianScript(raw))
        }}
      />
      <button
        type="button"
        className="password-wrap__toggle"
        aria-label={visible ? t.auth.hidePassword : t.auth.showPassword}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => setVisible((v) => !v)}
      >
        {visible ? <IconEyeOff size={18} /> : <IconEye size={18} />}
      </button>
    </div>
  )
}
