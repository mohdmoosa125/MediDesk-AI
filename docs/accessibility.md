# MediDesk AI — Accessibility audit (WCAG 2.2 AA)

| | |
| --- | --- |
| Document status | Work package A11Y. Automated audit plus scripted manual checks, then fixes. **Not a certified conformance claim.** |
| Date | 2026-11-18 |
| Target | WCAG 2.2 level AA (PRD NFR-18), patient-screen rules in NFR-19/20/21 |
| Scope | Frontend only (`frontend/src`). Patient screens first (kiosk `/kiosk`, phone `/i/<code>`), then all staff screens |
| Data | Synthetic only (demo Facility, visits created through the API as `reception.demo`) |
| Prepared by | BMAD UX designer (Sally) and developer (Amelia) roles, AI-assisted |

> No screen reader was used by a person, and no patient or staff member took part. The results show that the automated checks pass and that the scripted keyboard and accessibility-tree checks behave as intended. They do not show that the product is usable for elderly, low-literacy or blind patients, or for Hindi screen-reader users. Section 7 lists what still needs real users and real assistive technology.

## 1. Method

1. **Automated rules:** axe-core **4.12.1** (via `axe-playwright-python`) in Chromium 1248 (headless, Playwright for Python), tags `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa` and `best-practice`. Violations and "needs review" (incomplete) results were recorded for every screen state.
2. **Custom checks run on every screen state (same script):**
   - **Target size:** every visible control; a checkbox or radio inside its label is measured by the label. Staff screens need ≥ 24 × 24 px (WCAG 2.5.8). Patient screens need ≥ 48 × 48 px (PRD NFR-19; stricter than WCAG). Inline links in running text are exempt.
   - **Language of parts:** every visible text node containing Devanagari must sit inside an element with `lang="hi"` (or `mr`); the same check is made for `aria-label` values.
   - **Reflow:** `document.documentElement.scrollWidth − innerWidth` (horizontal page scroll).
   - **Structure:** number of `main` landmarks, `h1` texts, `document.title`.
3. **Viewports and text size:** every screen at 1366 × 900 (counter PC / kiosk) and 390 × 844 (phone). Patient screens were also run at **200 % text size**: the root font size was set to 200 %, which doubles every rem/em-based size. This is how Tailwind sizes text, so it approximates browser text zoom. It is not the browser's own zoom setting (see section 7).
4. **Patient flows driven end to end:** start (empty-form error, help without a session) → language → privacy notice → voice agreement → question 1 (validation error, the other view: chat or one-per-screen) → safety instruction (a synthetic "Chest pain" answer triggers the placeholder rule) → text question with voice input → check critical answers → submit → thank-you. Runs: kiosk EN/HI at 1366, kiosk EN/HI at 1366 with 200 % text, kiosk EN at 390, phone EN/HI at 390, phone EN/HI at 390 with 200 % text, phone EN at 1366, and the phone chat view with earlier answers (EN, HI). The kiosk inactivity warning was triggered by waiting.
5. **Keyboard:** scripted Tab walks on the main screens. Each stop records the element and whether a focus indicator is visible (non-`none` outline or box-shadow) and not covered by another element. Dialogs were checked for four things: focus moves inside, Tab stays inside for 15 presses, Escape closes, and focus returns to the opener. The skip link was checked as well.
6. **Screen-reader semantics:** the accessibility tree was captured with Playwright `locator.aria_snapshot()` for the main states. These show names, roles, landmarks, heading levels, live regions, pressed and invalid states. They were reviewed by hand.
7. **Colour contrast:** every design token pair was computed with the WCAG formula. axe checked rendered text.
8. **Unit regression tests** (Vitest + Testing Library) cover each fix (section 6).

Audit scripts (kept outside the repository, in the session scratchpad): `a11ylib.py` (axe + custom checks), `scan_patient.py`, `scan_staff.py`, `compare.py`. To re-create them: Playwright for Python with `executable_path` set to the Chromium at `E:\dev-cache\ms-playwright\chromium-1248\chrome-win64\chrome.exe`, then `uv run --with playwright --with axe-playwright-python --with httpx python scan_patient.py OUT TAG`.

## 2. Screens covered

**Patient (101 scanned states after the fixes; 99 before, when the safety step was not reached):** kiosk start, start with error, start with help message, language, privacy notice, voice agreement, question (one-per-screen and chat view), question with validation error, kiosk inactivity warning, safety instruction, text question with voice input, check-critical-answers, thank-you/declined, phone chat history. All of these were checked in English and Hindi, at 1366 and 390 px, and at 200 % text.

**Staff (58 states):** login, login error, page-not-found, dashboard, patients, register patient, patient profile, OPD queue, visit (with the status dialog), staff-assisted intake, messages, alerts, Alert Station session, full-screen station view, My security, review queue, review page (with the approval dialog), questionnaires (clinician and admin), users (with the edit dialog), Facility settings, safety rules, audit log (Facility Admin and Technical Admin), system status (both admins). Each was checked at 1366 and 390 px.

## 3. Results summary

| | Before | After |
| --- | --- | --- |
| axe violations — patient screens | **570 nodes** on 99 states (`region` 99 states, `page-has-heading-one` 99, `landmark-one-main` 75, `scrollable-region-focusable` 7) | **0** on 101 states |
| axe violations — staff screens | 2 nodes (`scrollable-region-focusable`, audit log at 390 px) | **0** on 58 states |
| Devanagari text without `lang="hi"` | 358 patient + 11 staff instances | **0** |
| Pages with horizontal scroll | 8 patient (phone, 200 % text: 135–146 px) + 13 staff (390 px: 83–234 px) | **0** |
| Targets below the limit | 86 staff controls under 24 px (patient screens all ≥ 44 px) | **0** (patient screens now checked at 48 px) |
| Distinct tab titles | 1 ("MediDesk AI" everywhere) | every screen has its own |
| Dialog keyboard checks | approval dialog failed 3 of 4 checks | all 4 checks pass on every dialog tested |

axe "needs review" results that remain are `color-contrast` items axe cannot decide: text over translucent tints, and status badges inside table rows with a hover tint. Every token pair behind them was computed by hand (section 5.6), and all pass.

### Per patient step (all variants combined: kiosk/phone × EN/HI × 1366/390 × 100/200 % text)

| Step | States (before / after) | axe nodes | Hindi without `lang` | Pages with h-scroll |
| --- | --- | --- | --- | --- |
| start | 10 / 10 | 20 → 0 | 10 → 0 | 0 → 0 |
| start with error | 2 / 2 | 4 → 0 | 2 → 0 | 0 → 0 |
| start, help pressed | 2 / 2 | 4 → 0 | 2 → 0 | 0 → 0 |
| language | 10 / 10 | 50 → 0 | 0 → 0 | 0 → 0 |
| privacy notice | 10 / 10 | 67 → 0 | 36 → 0 | 0 → 0 |
| voice agreement | 10 / 10 | 50 → 0 | 36 → 0 | 0 → 0 |
| question 1 | 10 / 10 | 50 → 0 | 68 → 0 | 2 → 0 |
| question 1, other view | 10 / 10 | 50 → 0 | 68 → 0 | 2 → 0 |
| question with error | 2 / 2 | 10 → 0 | 0 → 0 | 0 → 0 |
| kiosk inactivity warning | 1 / 1 | 5 → 0 | 0 → 0 | 0 → 0 |
| safety instruction | 0 / 2 | – → 0 | – → 0 | – → 0 |
| text question + voice | 10 / 10 | 110 → 0 | 58 → 0 | 2 → 0 |
| check answers | 10 / 10 | 120 → 0 | 56 → 0 | 2 → 0 |
| thank you | 10 / 10 | 20 → 0 | 10 → 0 | 0 → 0 |
| chat history (phone) | 2 / 2 | 10 → 0 | 12 → 0 | 0 → 0 |

### Staff screens with findings (all other staff states were already 0 everywhere)

| Screen @ width | axe nodes | Small targets | Hindi without `lang` | H-scroll px |
| --- | --- | --- | --- | --- |
| audit @390 (both admins) | 1 → 0 | 0 → 0 | 0 → 0 | 83 → 0 |
| queue @1366 / @390 | 0 | 20 → 0 | 0 | 0 / 234 → 0 |
| review queue @1366 / @390 | 0 | 1 / 5 → 0 | 0 | 0 / 151 → 0 |
| review @1366 / @390, approval dialog | 0 | 2–3 → 0 | 0 | 0 / 151 → 0 |
| visit (+ status dialog) @1366 / @390 | 0 | 2 → 0 | 1 → 0 | 0 |
| patient profile @1366 / @390 | 0 | 0 | 1 → 0 | 0 |
| facility @1366 / @390 | 0 | 11 → 0 | 2 → 0 | 0 / 108 → 0 |
| safety rules @1366 / @390 | 0 | 1 → 0 | 1 → 0 | 0 / 83 → 0 |
| users @390, edit dialog @1366 | 0 | 0 / 5 → 0 | 0 | 83 → 0 |
| messages @390 | 0 | 0 | 0 | 95 → 0 |
| questionnaires, status, alerts (nurse/station) @390 | 0 | 0–4 → 0 | 0 | 83–151 → 0 |
| assist @1366 / @390 | 0 | 1 → 0 | 0 | 0 |

## 4. Findings

Severity: **Serious** = blocks or misleads a group of users on a core task. **Moderate** = a real barrier with a workaround. **Minor** = small friction or a best-practice gap.

| ID | WCAG 2.2 criterion | Screen(s) | Severity | Finding | Fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| A-01 | 3.1.1 Language of Page, 3.1.2 Language of Parts | All patient screens in Hindi; bilingual start screen; staff language names | Serious | The page is `lang="en"`. Hindi questions, buttons, notices and the demo banner were not marked as Hindi (369 instances), so a screen reader would read Devanagari with an English voice or skip it. The bilingual "Ask staff for help / स्टाफ़ से मदद माँगें" button and language names such as "हिन्दी (Hindi)" had the same problem. | The intake flow root carries `lang={language}`. Bilingual halves, language names (`LanguageLabel`), the done screen and the safety-rule list carry their own `lang`. English staff lines inside a Hindi flow are marked `lang="en"`. | Fixed |
| A-02 | 2.2.1 Timing Adjustable | Phone intake | Serious | The server ends a phone session after 10 minutes without a saved answer. There was no warning and no way to extend it, and a slow typist writing a long answer could lose the form. | Warning 2 minutes before the limit with "I am still here". While the patient touches or types, the page tells the server once a minute (`GET /intake/session`), so the limit counts from the last touch. With no activity, the form closes and the "timed out" message shows. The kiosk keeps its 20-second warning. | Fixed |
| A-03 | 4.1.3 Status Messages (and 2.2.1) | Kiosk inactivity warning | Serious | The warning was a `role="alert"` whose text changed every second, so screen readers would re-announce "…close in 19 seconds", "18"… and talk over the patient. | The visible countdown is `aria-hidden`. A separate visually hidden alert announces only at fixed steps (kiosk: 20, 10 s; phone: 120, 60, 30, 10 s). | Fixed |
| A-04 | 3.3.1 Error Identification, 1.3.1, 3.3.2 | Question screens | Serious | The "Please give an answer, or choose one of the buttons below" error showed below the "unwell" line, under the buttons it said were "below". It was not linked to the question. | The error is shown directly under the answer, above the other-option buttons, and is added to the question's `aria-describedby` (fieldset or field). Save errors on a question use the same place. | Fixed |
| A-05 | 1.4.4 Resize Text, 1.4.10 Reflow | Phone at 200 % text | Serious | The page scrolled sideways by 135–146 px: a `<fieldset>` is min-content wide by default, and the Next button had a fixed 10 rem minimum width. | `min-w-0` on the question fieldset. The form navigation wraps, and the button minimum is `min(10rem, 100%)`. | Fixed |
| A-06 | 2.1.1 Keyboard (axe `scrollable-region-focusable`) | Privacy notice at 200 % text; audit table at 390 px | Serious | Scrollable boxes could not be reached or scrolled with the keyboard. | The privacy notice is a focusable `region` named by its heading. All wide tables use the new `TableScroll` (focusable named region). | Fixed |
| A-07 | 2.4.3 Focus Order, 4.1.2 (`aria-modal`) | Review → "Approve this version…" dialog | Serious | Tab left the modal and reached the page behind it. Once focus was outside, Escape no longer closed the dialog, and closing did not return focus to the opener. | Tab and Shift+Tab wrap inside the dialog, Escape is handled, and focus returns to the opener (captured before autofocus fields take focus). | Fixed |
| A-08 | 1.3.1 Info and Relationships, 2.4.6 (axe `region`, `landmark-one-main`, `page-has-heading-one`) | All patient screens | Moderate | No `main` landmark on any step after the start screen and no `h1`, and the demo banner and help button sat outside landmarks. Screen-reader users could not jump to the question. | Banner landmark (demo banner, facility, help, view toggle) plus `main`. The step heading is the page `h1` (focused on each step, as before). Staff-assisted intake keeps `h2` under the staff page's `h1` (`StepHeadingLevel`) and uses no nested `main`. | Fixed |
| A-09 | 1.4.11 Non-text Contrast | Text fields, selects, patient option cards and secondary/quiet buttons | Moderate | Field and button outlines used `#d9e0e7`: 1.33:1 on white. Low-vision patients could not see where to type. | New token `--color-border-strong` `#7b8a99` (3.54:1 on white, 3.32:1 on the page background) for form controls, patient option cards, patient secondary buttons and the privacy-notice box. Card borders stay light (decorative). | Fixed |
| A-10 | 1.4.1 Use of Color | View toggle, Don't know / Prefer not to say buttons, active staff navigation item, selected conversation | Moderate | The selected state was mainly a colour tint (pressed buttons also turned bold). | Pressed patient toggles show a ✓ (hidden from screen readers, which already hear "pressed"). The active navigation item is underlined, and the selected conversation has a left bar. | Fixed |
| A-11 | 1.4.10 Reflow | 13 staff screens at 390 px | Moderate | The pages scrolled sideways by 83–234 px. Screen-reader-only badge text ("open alerts") inside the scrolling navigation and tables was positioned against the page, and grid columns took the min-content width of tables (Facility, Messages). | `relative` on the navigation and table scroll areas. `min-w-0` on grid children of the Facility and Messages pages. | Fixed |
| A-12 | 2.4.11 Focus Not Obscured (Minimum), 2.4.3 | Full-screen Alert Station view | Moderate | The overlay covered the staff header and navigation, but they stayed in the Tab order, so focus disappeared behind the overlay. | While the station view is shown, the shell's chrome (`data-app-chrome`) is `inert`. | Fixed |
| A-13 | 4.1.3 Status Messages | Alerts page and Alert Station | Moderate | New safety alerts were signalled only by an optional beep (off by default) and a refreshed list. Screen-reader users got no notice. | A polite status line: "N new safety alert(s) at HH:MM". | Fixed |
| A-14 | 2.4.2 Page Titled | Every screen | Moderate | Every screen was titled "MediDesk AI". | `PageHeader` sets "‹page› · MediDesk AI". Screens with patient details use a neutral title ("Patient profile", "Visit GM-001", "Review GM-001"), because tab titles are kept in browser history and patient data must not go into browser storage. Patient screens use "OPD intake form · MediDesk AI". | Fixed |
| A-15 | 2.4.7 Focus Visible | Date filters (queue, audit); patient date question | Moderate | Chromium moves focus to the date field's own calendar button, so the focus ring disappeared. | The ring is also drawn on `:focus-within` for date/time inputs. The global ring is now 3 px. | Fixed |
| A-16 | 2.5.8 Target Size (Minimum) | Queue, review queue, visit, alert cards, Facility, Users dialog, safety rules, care-team chat | Minor | 86 links and checkbox labels were 19–20 px tall. Most met the spacing exception, but not reliably. | `min-h-6` (24 px) on these links and labels, and 32 px staff navigation links. | Fixed |
| A-17 | 2.4.1 Bypass Blocks | Staff screens | Minor | There was no skip link; landmarks existed. | The first Tab stop is "Skip to main content", which focuses `main`. | Fixed |
| A-18 | 4.1.2 Name, Role, Value (axe `aria-prohibited-attr`) | Visit → intake code | Minor | `aria-label` on a `<p>` is ignored by many screen readers. | The visible code is `aria-hidden`, and hidden text says "Intake code K 7 P 2 Q X". | Fixed |
| A-19 | 3.3.2 Labels or Instructions | Check-answers step | Minor | The disabled "Submit my answers" button did not point to the reason it was disabled. | The reason line is linked with `aria-describedby`. | Fixed |
| A-20 | 2.5.3 / readability | Back / Next buttons | Minor | Screen readers read "left arrow Back" and "Next right arrow". | Arrows are `aria-hidden`. The navigation landmark is named in the patient's language ("Move between questions" / "प्रश्नों के बीच आगे-पीछे जाएँ"). | Fixed |
| A-21 | 2.3.3 (AAA) / PRD NFR-21 | Spinners, recording pulse, chat scroll | Minor | Under reduced motion, infinite animations still looped at 0.01 ms (flicker), and smooth scrolling was not disabled globally. | Reduced motion also sets `animation-iteration-count: 1` and `scroll-behavior: auto`. | Fixed |
| A-22 | PRD NFR-19 (18 px minimum body text on patient screens) | Phone questions | Minor | Question help, "Choose all that apply", the "feel very unwell" line and the privacy notice were 15–16 px on the phone. | Shown at full body size (18 px phone, 24 px kiosk). | Fixed |
| A-23 | PRD NFR-19 | Phone and kiosk: facility/department line, progress label, information strips, demo banner, "screen will close" line | Minor | Secondary labels are 14–16 px on the phone (0.8–0.85 em). | Not changed. These are labels, not reading text, and they pass WCAG (no minimum size; 200 % resize works). Review in user testing. | Open (accepted for now) |
| A-24 | 2.4.3 / 4.1.3 | Staff single-page navigation | Minor | After a route change in the staff app, focus stays on the clicked link, and there is no "page changed" announcement. The tab title now changes, and patient steps move focus to the new heading. | Fixed 2026-11-18 (lead): `components/useFocusMainOnNavigate.ts` in `AppShell` moves focus to the new page's `h1` (`tabindex="-1"`, not a Tab stop) after a path change, the same pattern as the patient steps. Focus is left alone on first load, on query-string-only changes (filters) and when the new page already focused a field inside main; with no heading yet (lazy page loading) main is focused. Unit tests (4) and a Chromium keyboard check (queue, review, patients: focus on the heading; next Tab stays in the page). Still to confirm with NVDA users. | Fixed (needs NVDA check) |
| A-25 | 1.3.1 / 3.1.2 | Patient registration and edit: "Preferred language" select | Minor | `<option>` text like "हिन्दी (Hindi)" cannot carry a separate `lang` for its Hindi half. | Not changed (would need a custom listbox). The English name follows in brackets. | Open |
| A-26 | — (PDF/UA, outside WCAG web scope) | Approved-report PDF, intake slip print | Minor | PDFs from reportlab are not tagged. | Not assessed here. Needs its own work package if a hospital requires accessible PDFs. | Open |

Checks that passed with no changes: login and two-step sign-in (labels, `autocomplete="username"`, `current-password`, `one-time-code`, errors in `role="alert"`, no cognitive test, paste allowed: 3.3.8); `Field` component (label, hint and error linked); status badges (text plus icon, never colour alone: 1.4.1, NFR-20); the shared `Dialog` (labelled, Tab trap, Escape, focus return); care-team chat (`role="log"`, polite); voice input (named button, polite status, errors in `role="alert"`, recording pulse respects reduced motion); review page (origin labels in words, highlighted source marked with a "Source" badge, not only a ring); visit/queue status badges; patient chat view (each bubble has a real "Change" button; tapping the bubble is only a shortcut).

## 5. Manual checks (what axe cannot decide)

### 5.1 Keyboard only and visible focus
Tab walks on login, dashboard, patients, profile, queue, visit, alerts, review queue, review, users, Facility and audit (staff), and on start, privacy notice, question and check-answers (kiosk and phone). After the fixes, every stop shows a visible 3 px ring and none is hidden behind another element. Order follows reading order: skip link → header → navigation → page. On patient steps, focus starts on the step heading, then answers → other options → Back/Next, then wraps to Help and the view toggle in the header. The privacy notice box is a Tab stop. No keyboard trap was found outside modal dialogs.

### 5.2 Dialogs: focus in, trap, Escape, focus return
| Dialog | Focus moves in | Tab stays inside | Escape closes | Focus returns |
| --- | --- | --- | --- | --- |
| Visit → status change ("Cancel visit?") | yes | yes | yes | yes |
| Users → Edit user | yes | yes | yes | yes |
| Review → Approve version (before) | yes | **no** | **no** | **no** |
| Review → Approve version (after) | yes | yes | yes | yes |

### 5.3 Screen-reader names, roles and live regions (accessibility tree)
- **Patient steps:** banner (demo banner, facility, "Ask staff for help", "How to show the questions" group with pressed state) → `main` → step `h1` → answers in a named `group` (the question) with help text and the error as description → "Other options" group → "Move between questions" navigation. Progress is a `progressbar` named "Question 1 of 10".
- **Live regions:** inactivity warning (`alert`, stepped), safety instruction (`alert` with heading), validation and save errors (`alert`), help request result (`status`), voice status (`status`, polite), new alerts (`status`, polite), care-team messages (`log`), thank-you countdown (`timer`, not announced).
- **Staff:** one `main` and one `h1` per page, navigation landmark "Main" with `aria-current="page"`, and tables with captions and named, focusable scroll regions.

### 5.4 Target size
Patient screens: every control is at least 48 × 48 px (buttons `min-h-12`, option cards `min-h-14`, the microphone button `min-h-16`, "Change" in chat `min-h-12`). Staff screens: every control is at least 24 px tall after A-16 (the visually hidden skip link is excluded; it is 24+ px when focused).

### 5.5 Language
The patient flow follows the chosen language (`lang` on the flow root and on the chat card, voice input, done screen). English-only staff text inside it is marked `lang="en"`. Remaining Hindi without its own `lang`: none found (0 of 369 earlier instances).

### 5.6 Colour contrast (computed from the design tokens)
| Pair | Ratio | Needed |
| --- | --- | --- |
| ink-muted `#5b6b7a` on page `#f6f8fa` / white / brand-50 / warn-bg | 5.15 / 5.48 / 4.90 / 5.03 | 4.5 |
| Demo banner: white on warn-fg `#8a5300` (patient) | 6.33 | 4.5 |
| Demo banner: warn-fg on warn-bg (staff) | 5.81 | 4.5 |
| Status badges: ok 5.84 · warn 5.81 · danger 6.43 · info 7.03 | ≥ 5.8 | 4.5 |
| White on brand-600 (primary buttons) / brand-700 (chat answer bubble) | 4.94 / 6.97 | 4.5 |
| White on danger-fg (recording, Raise alert) | 7.45 | 4.5 |
| Active nav brand-700 on brand-50 | 6.23 | 4.5 |
| Focus ring brand-600 on white / page | 4.94 / 4.64 | 3 (non-text) |
| Field outline: border-strong `#7b8a99` on white / page (after A-09) | 3.54 / 3.32 | 3 (non-text) |
| Field outline before: `#d9e0e7` on white | 1.33 | 3 — **failed** |

### 5.7 Reduced motion
With `prefers-reduced-motion: reduce`, animations run once at 0.01 ms, transitions are instant, `scroll-behavior` is `auto`, and the chat view scrolls without animation (already coded). No decorative animation remains.

### 5.8 Information by colour alone
Statuses and badges use text plus an icon. The highlighted source answer has a "Source" badge. Pressed/selected states now have a tick, underline or bar (A-10). The "feel very unwell" line is red but fully written out.

### 5.9 Timeouts
Kiosk: 20-second visible warning, announced at 20 and 10 seconds, extended by "I am still here" or any touch, and the idle timeout is set by the Facility (30–600 s). Phone: 2-minute warning before the server's idle limit, announced at 120/60/30/10 seconds, and extended by "I am still here" or by activity (A-02). Voice recording keeps the timer alive on both channels.

## 6. Code changes (all in `frontend/src`)

- Shared: `styles/index.css` (strong border token, 3 px focus ring, date-input ring, reduced motion), `components/ui.tsx` (`PageHeader` tab title + `documentTitle`, `TableScroll`, stronger input border), new `components/useDocumentTitle.ts`, `components/AppShell.tsx` (skip link, focusable `main#main-content`, `relative` navigation, underlined active item, `data-app-chrome` markers), `app/App.tsx` (not-found title).
- Patient: `features/intake/IntakeFlow.tsx` (banner/main landmarks, `lang`, stepped timeout announcement, phone idle warning + keep-alive, error next to the question, wrapping navigation, submit reason), `PatientUi.tsx` (`h1` step heading with `StepHeadingLevel`, ✓ on pressed buttons, strong borders), `QuestionStep.tsx` (error placement and description, fieldset `min-w-0`, strong borders, full-size help), `StartForm.tsx` (errors linked to fields), `ConsentStep.tsx` (focusable named region), `HelpButton.tsx`, `DoneStep.tsx`, `ReviewStep.tsx` (`lang`), `KioskPage.tsx`, `PhoneIntakePage.tsx` (landmarks, title), `StaffIntakePage.tsx` (`h2` step headings), `useInactivity.ts` (keep-alive getter, `announcedSeconds`, `PHONE_WARNING_SECONDS`), `strings.ts` (`formNavigation` EN/HI, `INTAKE_PAGE_TITLE`).
- Staff: `features/review/ReviewActions.tsx` (approval dialog trap/Escape/focus return, 24 px labels), `features/alerts/AlertsPage.tsx` (new-alert announcement, inert chrome in station view, neutral title), new `features/admin/LanguageLabel.tsx` (used in `FacilityProfileForm`, `QuestionnaireViewer`, `SafetyRuleForm`, `VisitPanels`, `PatientProfilePage`), `SafetyRulesPage.tsx` (`lang` on language names), `encounters/IntakePanel.tsx` (intake-code text), `messages/MessagesPage.tsx` (reflow, selected bar), `admin/FacilityPage.tsx` (reflow), `TableScroll` in `AuditPage`, `QueuePage`, `UsersPage`, `ReviewQueuePage`, `PatientSearch`, `AiQualityCard`, 24 px targets in `VisitPanels`, `QueuePage`, `ReviewQueuePage`, `ReviewPage`, `AlertCard`, `ReportView`, `UserForm`, `FacilityProfileForm`, `SafetyRulesPage`, `CareTeamChat`, `StaffIntakePage`, neutral tab titles in `EncounterPage`, `PatientProfilePage`, `ReviewPage`, `StatusPage`, `LoginPage`, `ChangePasswordPage`.
- Tests: new `features/intake/Accessibility.test.tsx` (11 tests), new `tests/accessibility.test.tsx` (5 tests), and one approval-dialog keyboard test added to `features/review/ReviewPage.test.tsx`. Two existing assertions were adjusted to the corrected semantics: `EncounterPage.test.tsx` now finds the intake code by its hidden text instead of the prohibited `aria-label`, and `KioskPage.test.tsx` reads the warning from the single `alert` because the visible countdown is now separate.
- Results: `npm test` **276 passed (32 files)**, up from 259 (30 files) before this package; `npm run typecheck`, `npm run lint` (oxlint, no warnings) and `npm run build` are clean.

Decisions (made without asking, per project rules):
1. Patient touch targets are measured against 48 px (NFR-19), not WCAG's 24 px.
2. Tab titles never contain patient names (they end up in browser history).
3. The phone keep-alive only pings while the patient is active, so an abandoned phone still times out at the server's limit, and the client closes the form at the same time.
4. Card borders keep the light colour (decorative); only controls use the strong border.
5. The staff app now moves focus to the page heading on route change (A-24); NVDA users should confirm it does not disorient.
6. Hindi wording added here ("प्रश्नों के बीच आगे-पीछे जाएँ") is a SAMPLE, like the other Hindi strings, and needs fluent review.

## 7. Still to test with real users and real assistive technology

1. **NVDA + Chrome/Edge on Windows** (counter PC, kiosk if it runs Windows): full kiosk and staff flows. Check that a Hindi voice is installed (OneCore Hindi or eSpeak-NG) and switches on `lang="hi"`, that step headings are read on each new question, that the inactivity and safety alerts are not missed or doubled, the approval dialog, the Alert Station announcements, and the skip link. Also try JAWS if the hospital uses it.
2. **TalkBack + Chrome on Android** (patient phones, including low-cost devices): QR flow in Hindi and English, chat view (bubble order, "Change" buttons), voice recording with TalkBack running (speech may be recorded), the phone idle warning, and the date and number keyboards. iOS VoiceOver if patients use iPhones.
3. **Hindi readers:** fluent review of all Hindi strings (they are samples), back-translation, and how a Hindi TTS voice pronounces medical terms and the mixed Hindi/English lines.
4. **Elderly and low-literacy patients** (moderated usability with staff present): understanding the one-per-screen versus chat choice, "Don't know" / "Prefer not to say", the check-answers step, the privacy notice length, whether the 90 s kiosk timeout is long enough (Facility setting 30–600 s; consider ≥ 120 s), the size of secondary text (A-23), and whether read-aloud of questions (not built; M8 voice) is needed.
5. **Real browser zoom and text scaling:** 200 % and 400 % browser zoom (1.4.10 at 320 CSS px), Windows "Make text bigger", Android font size "Largest" with display size. Only root-font scaling was tested here.
6. **Windows High Contrast / forced colours:** check that focus rings, field borders, pressed ticks and badges remain visible.
7. **Kiosk hardware:** touch accuracy at the real screen size and height (including wheelchair reach), glare, and no physical keyboard (whether an on-screen keyboard is needed for the code and year).
8. **Switch/voice control** (Voice Access, Dragon): visible labels match accessible names (2.5.3) on all buttons.
9. **Accessible PDFs** (A-26) if required by the hospital.

Development completion is not an accessibility certification. A formal WCAG 2.2 AA conformance statement needs the tests in this section and an independent auditor.
