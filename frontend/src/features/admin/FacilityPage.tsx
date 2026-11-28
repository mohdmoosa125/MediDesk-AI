import { LoadingState, PageHeader } from '../../components/ui'
import { LoadError } from '../dashboard/shared/ErrorView'
import { useResource } from '../dashboard/shared/resource'
import { AiQualityCard } from './AiQualityCard'
import { AiSettingsCard } from './AiSettingsCard'
import { facilityApi } from './api'
import { DepartmentsCard } from './DepartmentsCard'
import { FacilityProfileForm } from './FacilityProfileForm'
import { KioskInterviewCard } from './KioskInterviewCard'
import { MfaSettingsCard } from './MfaSettingsCard'
import { VoiceSettingsCard } from './VoiceSettingsCard'

export function FacilityPage() {
  const facility = useResource((signal) => facilityApi.get(signal), 'facility')

  return (
    <div className="space-y-6">
      <PageHeader
        title="Facility settings"
        description="Profile, languages, AI drafting, voice answers, sign-in security and departments for this Facility."
      />
      {facility.state.status === 'loading' && <LoadingState label="Loading Facility settings…" />}
      {facility.state.status === 'error' && (
        <LoadError error={facility.state.error} onRetry={facility.retry} action="change Facility settings" />
      )}
      {facility.state.status === 'ready' && (
        <>
          <div className="grid gap-6 *:min-w-0 xl:grid-cols-2">
            <FacilityProfileForm facility={facility.state.data} onSaved={facility.setData} />
            <div className="space-y-6">
              <AiSettingsCard
                key={String(facility.state.data.ai_enabled)}
                facility={facility.state.data}
                onSaved={facility.setData}
              />
              <AiQualityCard />
            </div>
          </div>
          <div className="grid gap-6 *:min-w-0 xl:grid-cols-2">
            <VoiceSettingsCard facility={facility.state.data} onSaved={facility.setData} />
            <KioskInterviewCard facility={facility.state.data} onSaved={facility.setData} />
            <MfaSettingsCard facility={facility.state.data} onSaved={facility.setData} />
          </div>
        </>
      )}
      <DepartmentsCard />
    </div>
  )
}
