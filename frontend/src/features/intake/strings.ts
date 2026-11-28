/**
 * Patient-facing UI text.
 *
 * Hindi strings are SAMPLES written for synthetic testing. They have NOT been reviewed by a
 * fluent reviewer or back-translated, and must be reviewed before any real use.
 * Other facility languages fall back to English for the screen chrome; question text comes
 * from the questionnaire definition in the chosen language.
 *
 * Rule for every string here: never reassure, diagnose, or imply the patient is safe.
 */

export interface UiStrings {
  askHelp: string
  helpSending: string
  helpSent: string
  helpFailed: string
  helpNoSession: string
  unwellLine: string
  demoBanner: string
  sampleQuestionnaire: string
  sampleNotice: string
  staffAssistedBanner: string
  chooseLanguage: string
  greeting: (name: string, token: string) => string
  notYou: string
  consentTitle: string
  accept: string
  decline: string
  declinedMessage: string
  back: string
  next: string
  saving: string
  saveFailed: string
  tryAgain: string
  answerRequired: string
  textTooLong: (max: number) => string
  numberInvalid: string
  durationInvalid: string
  dateInvalid: string
  dontKnow: string
  preferNot: string
  notApplicable: string
  needHelp: string
  otherOptions: string
  yes: string
  no: string
  progress: (current: number, total: number) => string
  typeAnswer: string
  amount: string
  unit: string
  units: Record<string, string>
  number: string
  date: string
  chooseAll: string
  reviewTitle: string
  reviewIntro: string
  reviewNothing: string
  confirmCorrect: string
  noConfirmNeeded: string
  notAnsweredYet: string
  change: string
  submit: string
  submitFailed: string
  confirmRequired: string
  doneTitle: string
  doneMessage: string
  printing: string
  printed: string
  printFailed: string
  returningIn: (seconds: number) => string
  safetyTitle: string
  safetyPlaceholder: string
  understand: string
  timeoutWarning: (seconds: number) => string
  stillHere: string
  expired: string
  stateLabels: Record<string, string>
  // v2 — voice answers (patient wording)
  voiceConsentTitle: string
  voiceConsentIntro: string
  voiceConsentHow: string
  voiceAudioDeleted: string
  voiceAudioKept: string
  voiceConsentTypeInstead: string
  voiceAccept: string
  voiceDecline: string
  // v2 — voice answers (staff-assisted wording: the staff member records with agreement)
  voiceConsentStaffTitle: string
  voiceConsentStaffIntro: string
  voiceConsentStaffHow: string
  voiceAudioDeletedStaff: string
  voiceAudioKeptStaff: string
  voiceConsentStaffAsk: string
  voiceAcceptStaff: string
  voiceDeclineStaff: string
  voiceConsentFailed: string
  voiceOrSpeak: string
  voiceCheckText: string
  voiceCheckMedicines: string
  voiceUseThis: string
  voiceTypeInstead: string
  voiceConfirmFirst: string
  chatNotADoctor: string
  // v2 — chat view
  viewChoice: string
  chatView: string
  singleView: string
  conversation: string
  // accessibility
  formNavigation: string
  // Kiosk AI interview (follow-up questions, spoken questions)
  interviewLabel: string
  interviewProgress: (seq: number) => string
  interviewHistory: string
  speechControls: string
  repeatQuestion: string
  mute: string
  unmute: string
  answerMode: string
  modeSpeak: string
  modeType: string
  ttsUnavailable: string
  somethingElse: string
  sendAnswer: string
  interviewSaveFailed: string
  interviewLoading: string
  /** Spoken after a follow-up question that has answer choices. */
  spokenOptions: (choices: string[]) => string
  /** Review step: the follow-up questions and answers. */
  reviewFollowups: string
  // Story 9: language switch on the patient screens
  languageSwitch: string
  languageSwitchFailed: string
}

export const EN: UiStrings = {
  askHelp: 'Ask staff for help',
  helpSending: 'Sending…',
  helpSent: 'Your request for help was sent. Please also tell any staff member near you.',
  helpFailed: 'The request could not be sent. Please tell any staff member near you.',
  helpNoSession: 'Please go to the registration desk or tell any staff member near you.',
  unwellLine: 'If you feel very unwell, tell a staff member now.',
  demoBanner: 'DEMO MODE — test data only. Do not enter real patient information.',
  sampleQuestionnaire: 'Sample questionnaire — requires clinician review',
  sampleNotice: 'Sample notice — must be replaced by the hospital’s reviewed text',
  staffAssistedBanner: 'Staff-assisted — read each question to the patient',
  chooseLanguage: 'Choose your language',
  greeting: (name, token) => `Hello, ${name}. Token ${token}.`,
  notYou: 'If this is not you, please ask staff for help.',
  consentTitle: 'Before we start',
  accept: 'I agree',
  decline: 'No, I do not agree',
  declinedMessage: 'You will be seen by the doctor in the usual way.',
  back: 'Back',
  next: 'Next',
  saving: 'Saving…',
  saveFailed:
    'Your answer was not saved. Please press Next to try again, or ask staff for help.',
  tryAgain: 'Try again',
  answerRequired: 'Please give an answer, or choose one of the buttons below.',
  textTooLong: (max) => `Please keep your answer shorter than ${max} characters.`,
  numberInvalid: 'Please enter a number.',
  durationInvalid: 'Please enter a number from 0 to 1000 and choose a unit.',
  dateInvalid: 'Please enter a date.',
  dontKnow: 'Don’t know',
  preferNot: 'Prefer not to say',
  notApplicable: 'Not applicable',
  needHelp: 'Need help with this question',
  otherOptions: 'Other options',
  yes: 'Yes',
  no: 'No',
  progress: (current, total) => `Question ${current} of ${total}`,
  typeAnswer: 'Your answer',
  amount: 'How many',
  unit: 'Unit',
  units: { hours: 'Hours', days: 'Days', weeks: 'Weeks', months: 'Months', years: 'Years' },
  number: 'Number',
  date: 'Date',
  chooseAll: 'Choose all that apply.',
  reviewTitle: 'Please check these answers',
  reviewIntro:
    'These answers are important for the doctor. Please check each one. Press “Change” to correct it.',
  reviewNothing: 'You have answered all the questions. Press Submit to send your answers.',
  confirmCorrect: 'This answer is correct',
  noConfirmNeeded: 'No confirmation needed',
  notAnsweredYet: 'Not answered yet',
  change: 'Change',
  submit: 'Submit my answers',
  submitFailed:
    'Your answers were not sent. Please try again, or ask staff for help.',
  confirmRequired: 'Please check and confirm each answer above before you submit.',
  doneTitle: 'Thank you',
  doneMessage:
    'Thank you. The doctor will review your information. Please also tell the doctor about any medicines or allergies.',
  printing: 'Printing your sheet…',
  printed: 'Please take your printed sheet to the doctor.',
  printFailed: 'Please ask the reception desk to print your sheet.',
  returningIn: (seconds) => `This screen will close in ${seconds} seconds.`,
  safetyTitle: 'Important — please do this now',
  safetyPlaceholder: 'Demo instruction (placeholder, not clinically validated)',
  understand: 'I understand',
  timeoutWarning: (seconds) =>
    `Are you still there? This form will close in ${seconds} seconds.`,
  stillHere: 'I am still here',
  expired: 'This form has timed out. Please ask staff for a new code.',
  stateLabels: {
    dont_know: 'Don’t know',
    prefer_not_to_answer: 'Prefer not to say',
    not_applicable: 'Not applicable',
    needs_help: 'Needs help',
    not_reached: 'Not answered',
  },
  voiceConsentTitle: 'Answer by speaking?',
  voiceConsentIntro: 'For some questions you can speak your answer instead of typing it.',
  voiceConsentHow:
    'Your voice is recorded and a computer turns it into text. You will see the text and can change it before you save it.',
  voiceAudioDeleted: 'The recording is deleted after it is turned into text.',
  voiceAudioKept: 'The hospital keeps a copy of the recording with your answers.',
  voiceConsentTypeInstead: 'You can always type your answers instead.',
  voiceAccept: 'Yes, I will speak',
  voiceDecline: 'No, I will type',
  voiceConsentStaffTitle: 'Voice recording — ask the patient first',
  voiceConsentStaffIntro:
    'For some questions you can record the spoken answer instead of typing it.',
  voiceConsentStaffHow:
    'A computer turns the recording into text. You check and correct the text before saving it.',
  voiceAudioDeletedStaff: 'The recording is deleted after it is turned into text.',
  voiceAudioKeptStaff: 'The hospital keeps a copy of the recording with the patient’s answers.',
  voiceConsentStaffAsk:
    'Ask the patient (or the person answering) whether they agree to their voice being recorded. If they do not agree, type their answers.',
  voiceAcceptStaff: 'The patient agrees',
  voiceDeclineStaff: 'No, I will type',
  voiceConsentFailed:
    'Your choice was not saved. Please try again, or choose “No, I will type”.',
  voiceOrSpeak: 'Or speak your answer',
  voiceCheckText: 'Check the text. Change anything that is wrong.',
  voiceCheckMedicines: 'Please check the medicine names carefully.',
  voiceUseThis: 'Correct — use this',
  voiceTypeInstead: 'Type instead',
  voiceConfirmFirst:
    'Please check the text from your voice. Press “Correct — use this”, “Say again” or “Type instead”.',
  chatNotADoctor: 'Automated questions from the hospital — not a doctor',
  viewChoice: 'How to show the questions',
  chatView: 'Chat view',
  singleView: 'One question per screen',
  conversation: 'Your answers so far',
  formNavigation: 'Move between questions',
  interviewLabel: 'More questions about your problem',
  interviewProgress: (seq) => `Extra question ${seq}`,
  interviewHistory: 'Your answers about your problem',
  speechControls: 'Spoken questions',
  repeatQuestion: 'Repeat question',
  mute: 'Mute',
  unmute: 'Unmute',
  answerMode: 'How to answer',
  modeSpeak: 'Speak',
  modeType: 'Type',
  ttsUnavailable: 'Voice not available — please read',
  somethingElse: 'Something else',
  sendAnswer: 'Send answer',
  interviewSaveFailed: 'Your answer was not saved. Please try again.',
  interviewLoading: 'Getting the next question…',
  spokenOptions: (choices) => `Options: ${choices.join(', ')}.`,
  reviewFollowups: 'More questions about your problem',
  languageSwitch: 'Language',
  languageSwitchFailed: 'The language was not changed. Please try again.',
}

// SAMPLE Hindi — pending fluent review and back-translation.
export const HI: UiStrings = {
  askHelp: 'स्टाफ़ से मदद माँगें',
  helpSending: 'भेजा जा रहा है…',
  helpSent: 'आपका मदद का अनुरोध भेज दिया गया है। कृपया पास के किसी स्टाफ़ सदस्य को भी बताएँ।',
  helpFailed: 'अनुरोध नहीं भेजा जा सका। कृपया पास के किसी स्टाफ़ सदस्य को बताएँ।',
  helpNoSession: 'कृपया रजिस्ट्रेशन डेस्क पर जाएँ या पास के किसी स्टाफ़ सदस्य को बताएँ।',
  unwellLine: 'अगर आप बहुत अस्वस्थ महसूस कर रहे हैं, तो अभी स्टाफ़ को बताएँ।',
  demoBanner: 'डेमो मोड — केवल परीक्षण डेटा। असली मरीज़ की जानकारी न डालें।',
  sampleQuestionnaire: 'नमूना प्रश्नावली — डॉक्टर द्वारा समीक्षा आवश्यक',
  sampleNotice: 'नमूना सूचना — अस्पताल द्वारा जाँचे गए पाठ से बदली जानी चाहिए',
  staffAssistedBanner: 'स्टाफ़ की सहायता से — हर प्रश्न मरीज़ को पढ़कर सुनाएँ',
  chooseLanguage: 'अपनी भाषा चुनें',
  greeting: (name, token) => `नमस्ते, ${name}। टोकन ${token}।`,
  notYou: 'अगर यह आप नहीं हैं, तो कृपया स्टाफ़ से मदद माँगें।',
  consentTitle: 'शुरू करने से पहले',
  accept: 'मैं सहमत हूँ',
  decline: 'नहीं, मैं सहमत नहीं हूँ',
  declinedMessage: 'डॉक्टर आपको सामान्य तरीके से देखेंगे।',
  back: 'पीछे',
  next: 'आगे',
  saving: 'सहेजा जा रहा है…',
  saveFailed:
    'आपका जवाब सहेजा नहीं गया। कृपया दोबारा कोशिश करने के लिए "आगे" दबाएँ, या स्टाफ़ से मदद माँगें।',
  tryAgain: 'दोबारा कोशिश करें',
  answerRequired: 'कृपया जवाब दें, या नीचे दिए गए बटनों में से एक चुनें।',
  textTooLong: (max) => `कृपया अपना जवाब ${max} अक्षरों से छोटा रखें।`,
  numberInvalid: 'कृपया एक संख्या लिखें।',
  durationInvalid: 'कृपया 0 से 1000 तक की संख्या लिखें और इकाई चुनें।',
  dateInvalid: 'कृपया तारीख़ लिखें।',
  dontKnow: 'पता नहीं',
  preferNot: 'नहीं बताना चाहते',
  notApplicable: 'लागू नहीं',
  needHelp: 'इस प्रश्न में मदद चाहिए',
  otherOptions: 'अन्य विकल्प',
  yes: 'हाँ',
  no: 'नहीं',
  progress: (current, total) => `प्रश्न ${current} / ${total}`,
  typeAnswer: 'आपका जवाब',
  amount: 'कितने',
  unit: 'इकाई',
  units: { hours: 'घंटे', days: 'दिन', weeks: 'हफ़्ते', months: 'महीने', years: 'साल' },
  number: 'संख्या',
  date: 'तारीख़',
  chooseAll: 'जो भी लागू हों, सब चुनें।',
  reviewTitle: 'कृपया ये जवाब जाँचें',
  reviewIntro:
    'ये जवाब डॉक्टर के लिए ज़रूरी हैं। कृपया हर एक को जाँचें। सुधारने के लिए "बदलें" दबाएँ।',
  reviewNothing: 'आपने सभी प्रश्नों के जवाब दे दिए हैं। अपने जवाब भेजने के लिए "जमा करें" दबाएँ।',
  confirmCorrect: 'यह जवाब सही है',
  noConfirmNeeded: 'पुष्टि की ज़रूरत नहीं',
  notAnsweredYet: 'अभी जवाब नहीं दिया',
  change: 'बदलें',
  submit: 'मेरे जवाब जमा करें',
  submitFailed: 'आपके जवाब नहीं भेजे जा सके। कृपया दोबारा कोशिश करें, या स्टाफ़ से मदद माँगें।',
  confirmRequired: 'जमा करने से पहले कृपया ऊपर दिए हर जवाब को जाँचकर पुष्टि करें।',
  doneTitle: 'धन्यवाद',
  doneMessage:
    'धन्यवाद। डॉक्टर आपकी जानकारी देखेंगे। कृपया डॉक्टर को अपनी दवाओं या एलर्जी के बारे में भी बताएँ।',
  printing: 'आपकी शीट प्रिंट हो रही है…',
  printed: 'कृपया प्रिंट की हुई शीट डॉक्टर के पास ले जाएँ।',
  printFailed: 'कृपया शीट प्रिंट करने के लिए रिसेप्शन डेस्क से कहें।',
  returningIn: (seconds) => `यह स्क्रीन ${seconds} सेकंड में बंद हो जाएगी।`,
  safetyTitle: 'ज़रूरी — कृपया अभी यह करें',
  safetyPlaceholder: 'डेमो निर्देश (प्लेसहोल्डर, चिकित्सकीय रूप से सत्यापित नहीं)',
  understand: 'मैं समझ गया/गई',
  timeoutWarning: (seconds) => `क्या आप अभी भी यहाँ हैं? यह फ़ॉर्म ${seconds} सेकंड में बंद हो जाएगा।`,
  stillHere: 'मैं यहाँ हूँ',
  expired: 'इस फ़ॉर्म का समय समाप्त हो गया है। कृपया स्टाफ़ से नया कोड माँगें।',
  stateLabels: {
    dont_know: 'पता नहीं',
    prefer_not_to_answer: 'नहीं बताना चाहते',
    not_applicable: 'लागू नहीं',
    needs_help: 'मदद चाहिए',
    not_reached: 'जवाब नहीं दिया',
  },
  // v2 voice + chat view — SAMPLE Hindi in simple everyday words, pending fluent review.
  voiceConsentTitle: 'बोलकर जवाब देना चाहेंगे?',
  voiceConsentIntro: 'कुछ प्रश्नों का जवाब आप लिखने के बजाय बोलकर दे सकते हैं।',
  voiceConsentHow:
    'आपकी आवाज़ रिकॉर्ड होगी और कंप्यूटर उसे लिख देगा। सहेजने से पहले आप लिखा हुआ देख सकते हैं और बदल सकते हैं।',
  voiceAudioDeleted: 'लिखे जाने के बाद रिकॉर्डिंग मिटा दी जाती है।',
  voiceAudioKept: 'अस्पताल रिकॉर्डिंग की एक कॉपी आपके जवाबों के साथ रखता है।',
  voiceConsentTypeInstead: 'आप चाहें तो हमेशा लिखकर भी जवाब दे सकते हैं।',
  voiceAccept: 'हाँ, मैं बोलकर बताऊँगा/बताऊँगी',
  voiceDecline: 'नहीं, मैं लिखूँगा/लिखूँगी',
  voiceConsentStaffTitle: 'आवाज़ रिकॉर्डिंग — पहले मरीज़ से पूछें',
  voiceConsentStaffIntro: 'कुछ प्रश्नों का जवाब आप लिखने के बजाय बोला हुआ जवाब रिकॉर्ड कर सकते हैं।',
  voiceConsentStaffHow:
    'कंप्यूटर रिकॉर्डिंग को लिख देगा। सहेजने से पहले आप लिखा हुआ जाँचें और ठीक करें।',
  voiceAudioDeletedStaff: 'लिखे जाने के बाद रिकॉर्डिंग मिटा दी जाती है।',
  voiceAudioKeptStaff: 'अस्पताल रिकॉर्डिंग की एक कॉपी मरीज़ के जवाबों के साथ रखता है।',
  voiceConsentStaffAsk:
    'मरीज़ (या जवाब देने वाले व्यक्ति) से पूछें कि क्या वे अपनी आवाज़ रिकॉर्ड करने के लिए सहमत हैं। अगर वे सहमत नहीं हैं, तो उनके जवाब लिखें।',
  voiceAcceptStaff: 'मरीज़ सहमत हैं',
  voiceDeclineStaff: 'नहीं, मैं लिखूँगा/लिखूँगी',
  voiceConsentFailed:
    'आपकी पसंद सहेजी नहीं गई। कृपया फिर कोशिश करें, या "नहीं, मैं लिखूँगा/लिखूँगी" चुनें।',
  voiceOrSpeak: 'या बोलकर जवाब दें',
  voiceCheckText: 'लिखे हुए को जाँचें। जो गलत हो, उसे बदलें।',
  voiceCheckMedicines: 'कृपया दवाओं के नाम ध्यान से जाँचें।',
  voiceUseThis: 'सही है — यही रखें',
  voiceTypeInstead: 'लिखकर बताएँ',
  voiceConfirmFirst:
    'कृपया आपकी आवाज़ से लिखा गया जवाब जाँचें। "सही है — यही रखें", "फिर से बोलें" या "लिखकर बताएँ" दबाएँ।',
  chatNotADoctor: 'अस्पताल के तय किए गए प्रश्न — यह डॉक्टर नहीं है',
  viewChoice: 'प्रश्न कैसे दिखें',
  chatView: 'बातचीत की तरह',
  singleView: 'एक स्क्रीन पर एक प्रश्न',
  conversation: 'अब तक के आपके जवाब',
  formNavigation: 'प्रश्नों के बीच आगे-पीछे जाएँ',
  // Kiosk interview — SAMPLE Hindi, pending fluent review.
  interviewLabel: 'आपकी परेशानी के बारे में कुछ और प्रश्न',
  interviewProgress: (seq) => `अतिरिक्त प्रश्न ${seq}`,
  interviewHistory: 'आपकी परेशानी के बारे में आपके जवाब',
  speechControls: 'बोले गए प्रश्न',
  repeatQuestion: 'प्रश्न दोबारा सुनें',
  mute: 'आवाज़ बंद करें',
  unmute: 'आवाज़ चालू करें',
  answerMode: 'जवाब कैसे दें',
  modeSpeak: 'बोलकर',
  modeType: 'लिखकर',
  ttsUnavailable: 'आवाज़ उपलब्ध नहीं है — कृपया पढ़ें',
  somethingElse: 'कुछ और',
  sendAnswer: 'जवाब भेजें',
  interviewSaveFailed: 'आपका जवाब सहेजा नहीं गया। कृपया दोबारा कोशिश करें।',
  interviewLoading: 'अगला प्रश्न आ रहा है…',
  spokenOptions: (choices) => `विकल्प: ${choices.join(', ')}।`,
  reviewFollowups: 'आपकी परेशानी के बारे में कुछ और प्रश्न',
  // Story 9 — SAMPLE Hindi, pending fluent review.
  languageSwitch: 'भाषा',
  languageSwitchFailed: 'भाषा नहीं बदली गई। कृपया दोबारा कोशिश करें।',
}

/** Browser tab title on the kiosk and the patient's phone (no patient details). */
export const INTAKE_PAGE_TITLE = 'OPD intake form'

export function stringsFor(language: string | null | undefined): UiStrings {
  return language === 'hi' ? HI : EN
}

/** Language names shown in their own script on the language screen. */
export const LANGUAGE_NAMES: Record<string, string> = {
  en: 'English',
  hi: 'हिन्दी',
  mr: 'मराठी',
  bn: 'বাংলা',
  ta: 'தமிழ்',
  te: 'తెలుగు',
  gu: 'ગુજરાતી',
  kn: 'ಕನ್ನಡ',
  ml: 'മലയാളം',
  pa: 'ਪੰਜਾਬੀ',
  or: 'ଓଡ଼ିଆ',
}

/** Pick the text in `language`, falling back to English, then to any available text. */
export function localized(
  text: Record<string, string> | null | undefined,
  language: string | null | undefined,
): string {
  if (!text) return ''
  return (language && text[language]) || text.en || Object.values(text)[0] || ''
}
