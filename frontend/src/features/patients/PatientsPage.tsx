import { useState } from 'react'
import { Button, PageHeader } from '../../components/ui'
import { useAuth } from '../auth/auth'
import { PatientSearch } from './PatientSearch'
import { RegisterPatientForm } from './RegisterPatientForm'

export function PatientsPage() {
  const { hasRole } = useAuth()
  const canRegister = hasRole('facility_admin', 'registration_staff')
  const [registering, setRegistering] = useState(false)

  return (
    <div className="space-y-6">
      <PageHeader
        title="Patients"
        description="Search before registering, to avoid duplicate records."
        actions={
          canRegister && !registering ? (
            <Button onClick={() => setRegistering(true)}>Register patient</Button>
          ) : undefined
        }
      />
      {registering && canRegister && <RegisterPatientForm onCancel={() => setRegistering(false)} />}
      <PatientSearch />
    </div>
  )
}
