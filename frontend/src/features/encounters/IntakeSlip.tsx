import { formatDateTime } from '../../lib/format'

/**
 * Print-only intake slip: token, code, QR and short instructions in English and Hindi.
 * No clinical data and no patient name, in case the slip is lost.
 */
export function IntakeSlip({
  facilityName,
  token,
  code,
  qrUrl,
  expiresAt,
  timeZone,
}: {
  facilityName: string
  token: string
  code: string
  qrUrl: string | null | undefined
  expiresAt: string | null
  timeZone: string
}) {
  return (
    <>
      <style>{`@media print {
  body * { visibility: hidden !important; }
  #intake-slip, #intake-slip * { visibility: visible !important; }
  #intake-slip { position: absolute; left: 0; top: 0; width: 100%; padding: 12mm; }
}`}</style>
      <section id="intake-slip" aria-hidden="true" className="hidden text-black print:block">
        <p className="text-sm">{facilityName}</p>
        <p className="mt-2 text-lg">Token / टोकन</p>
        <p className="text-4xl font-bold">{token}</p>
        <p className="mt-4 text-lg">Intake code / कोड</p>
        <p className="font-mono text-5xl font-bold tracking-[0.3em]">{code}</p>
        {qrUrl && <img src={qrUrl} alt="" className="mt-4 h-48 w-48" />}
        {expiresAt && (
          <p className="mt-2 text-sm">
            Valid until / मान्य: {formatDateTime(expiresAt, timeZone)}
          </p>
        )}
        <ol className="mt-4 list-decimal space-y-2 pl-5 text-base">
          <li>
            Scan the QR code with your phone, or enter the code at the kiosk. You will be asked
            for your year of birth.
            <br />
            अपने फ़ोन से QR कोड स्कैन करें, या कियोस्क पर यह कोड डालें। आपसे आपका जन्म वर्ष पूछा
            जाएगा।
          </li>
          <li>
            Keep this slip with you. Do not share the code.
            <br />
            यह पर्ची अपने पास रखें। कोड किसी को न बताएँ।
          </li>
          <li>
            If you feel very unwell, tell a staff member now.
            <br />
            अगर आप बहुत अस्वस्थ महसूस कर रहे हैं, तो अभी स्टाफ़ को बताएँ।
          </li>
        </ol>
      </section>
    </>
  )
}
