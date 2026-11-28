# Printed report sheet (CAP-7)

A4 portrait, 1–2 pages, readable in black and white, Hindi and English text shaped (existing `report_pdf.draw_line` / Paragraph shaping).

## Every page
- **Header:**
  - Facility name
  - patient name
  - token
  - visit date
  - page x of y
- **Footer:** "Prepared by AI from the patient's own answers · NOT checked by a doctor · Not a diagnosis · Suggested tests are not orders" plus a sheet id and a short content fingerprint (first 16 hex characters of SHA-256).

## Body (in order)
1. **Safety alerts.** A boxed list, shown only if alerts exist. The text is the rule's neutral wording ("Patient answered: chest pain").
2. **Chief complaint**, in the patient's words.
3. **History of the complaint.** Statements from the AI follow-ups, each with its source in small text ("Q5 · patient said: '…'").
4. **Medicines and allergies** (verbatim), then **known conditions and surgeries**, then other history.
5. **Missing or unclear**: unanswered, don't-know, contradictory.
6. **Suggested tests — for the doctor to decide.** One row per test:
   - a large empty box (≥ 10 mm) labelled "Needed"
   - a second box labelled "Not needed"
   - the test name
   - the reason (small text)

   This is followed by "Doctor's notes" lines and "Doctor's name / signature / date" lines that the doctor fills in by pen. The system never prints a signature.
7. If there are no suggestions: "No test suggestions".

## Rules
- Only the content of the report version that was printed. The printed copy is stored as `{version id, content SHA-256, printed_at, printed_by (kiosk / staff user)}`.
- Reprint = same version, marked "Reprint", and audited.
- The language of headings and labels follows the session language. Patient quotes stay as spoken or typed.
