import type { PatientInput, Sex } from './api'

export interface PatientFormValues {
  full_name: string
  birth_year: string
  sex: Sex | ''
  preferred_language: string
  uhid: string
  mobile: string
}

export const EMPTY_PATIENT: PatientFormValues = {
  full_name: '',
  birth_year: '',
  sex: '',
  preferred_language: 'hi',
  uhid: '',
  mobile: '',
}

export type PatientFormErrors = Partial<Record<keyof PatientFormValues, string>>

export function validatePatient(
  values: PatientFormValues,
  currentYear = new Date().getFullYear(),
): PatientFormErrors {
  const errors: PatientFormErrors = {}
  const name = values.full_name.trim()
  if (name.length < 2) errors.full_name = 'Enter the full name (at least 2 characters).'
  else if (name.length > 200) errors.full_name = 'The name is too long (200 characters at most).'

  const year = Number(values.birth_year)
  if (!values.birth_year.trim()) errors.birth_year = 'Enter the year of birth.'
  else if (!/^\d{4}$/.test(values.birth_year.trim()) || year < 1900 || year > currentYear)
    errors.birth_year = `Enter a 4-digit year between 1900 and ${currentYear}.`

  if (!values.sex) errors.sex = 'Choose an option.'
  if (!values.preferred_language) errors.preferred_language = 'Choose a language.'

  const uhid = values.uhid.trim()
  if (uhid && !/^[A-Za-z0-9/-]{1,40}$/.test(uhid))
    errors.uhid = 'Use letters, numbers, "/" or "-" only (40 characters at most).'

  const mobile = values.mobile.trim()
  if (mobile && !/^[6-9]\d{9}$/.test(mobile))
    errors.mobile = 'Enter a 10-digit mobile number starting with 6, 7, 8 or 9.'
  return errors
}

export function toPatientInput(values: PatientFormValues): PatientInput {
  return {
    full_name: values.full_name.trim().replace(/\s+/g, ' '),
    birth_year: Number(values.birth_year.trim()),
    sex: values.sex as Sex,
    preferred_language: values.preferred_language,
    uhid: values.uhid.trim() || null,
    mobile: values.mobile.trim() || null,
  }
}
