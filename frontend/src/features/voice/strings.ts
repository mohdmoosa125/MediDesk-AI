/**
 * Labels for the VoiceInput component (used by patients and by clinicians).
 *
 * Hindi strings are SAMPLES in simple everyday words, written for synthetic testing. They are
 * PENDING fluent review and back-translation before any real use.
 *
 * Rule: never reassure, diagnose or imply the person is safe. Every failure tells the person
 * how to carry on (try again or type instead) — voice never blocks an answer.
 */

export interface VoiceStrings {
  tapToSpeak: string
  recordAgain: string
  tapToStop: string
  requesting: string
  stopping: string
  recording: string
  timer: (elapsed: string, max: string) => string
  autoStop: (seconds: number) => string
  countdown: (seconds: number) => string
  tooManyAttempts: string
  tooManyAttemptsStaff: string
  uploading: string
  recordingStarted: string
  transcriptReady: string
  insecureContext: string
  unsupported: string
  permissionDenied: string
  noDevice: string
  deviceBusy: string
  recordFailed: string
  noSpeech: string
  tooLarge: string
  unsupportedAudio: string
  consentRequired: string
  voiceDisabled: string
  notAllowed: string
  rateLimited: string
  sttFailed: string
  intakeExpired: string
  staffSignedOut: string
  network: string
  generic: string
}

export const VOICE_EN: VoiceStrings = {
  tapToSpeak: 'Tap to speak',
  recordAgain: 'Say again',
  tapToStop: 'Tap to stop',
  requesting: 'Starting the microphone…',
  stopping: 'Finishing the recording…',
  recording: 'Recording',
  timer: (elapsed, max) => `${elapsed} of ${max}`,
  autoStop: (seconds) => `Recording stops by itself after ${seconds} seconds.`,
  countdown: (seconds) => `Stopping in ${seconds}…`,
  tooManyAttempts: 'Please type your answer or press “Ask staff for help”.',
  tooManyAttemptsStaff: 'Voice is not working at the moment. Please type instead.',
  uploading: 'Turning your voice into text…',
  recordingStarted: 'Recording. Speak now. Tap the button again to stop.',
  transcriptReady: 'Your words were added as text. Please check them.',
  insecureContext:
    'The microphone cannot be used on this connection. Please type instead.',
  unsupported: 'This device cannot record voice here. Please type instead.',
  permissionDenied:
    'The microphone is blocked. Allow the microphone in the browser settings, or type instead.',
  noDevice: 'No microphone was found. Please type instead.',
  deviceBusy:
    'The microphone is being used by another app. Close that app and try again, or type instead.',
  recordFailed: 'The recording did not work. Please try again, or type instead.',
  noSpeech:
    'We could not hear any words. Please try again, speaking close to the device, or type instead.',
  tooLarge: 'The recording is too long. Please record a shorter answer, or type instead.',
  unsupportedAudio:
    'This device records sound in a format we cannot use. Please type instead.',
  consentRequired: 'Voice answers need agreement first. Please type instead.',
  voiceDisabled: 'Voice answers are turned off. Please type instead.',
  notAllowed: 'Voice cannot be used for this question. Please type instead.',
  rateLimited: 'Too many recordings. Please type instead.',
  sttFailed:
    'We could not turn the recording into text. Please try again or type your answer.',
  intakeExpired: 'This form has timed out. Please ask staff for help.',
  staffSignedOut: 'You are signed out. Please sign in again.',
  network: 'Could not reach the server. Please try again, or type instead.',
  generic: 'Something went wrong with the recording. Please try again, or type instead.',
}

// SAMPLE Hindi — pending fluent review and back-translation.
export const VOICE_HI: VoiceStrings = {
  tapToSpeak: 'बोलने के लिए दबाएँ',
  recordAgain: 'फिर से बोलें',
  tapToStop: 'रोकने के लिए दबाएँ',
  requesting: 'माइक शुरू हो रहा है…',
  stopping: 'रिकॉर्डिंग पूरी हो रही है…',
  recording: 'रिकॉर्ड हो रहा है',
  timer: (elapsed, max) => `${elapsed} / ${max}`,
  autoStop: (seconds) => `${seconds} सेकंड बाद रिकॉर्डिंग अपने-आप रुक जाएगी।`,
  countdown: (seconds) => `${seconds} सेकंड में रुकेगी…`,
  tooManyAttempts: 'कृपया अपना जवाब लिखें, या "स्टाफ़ से मदद माँगें" दबाएँ।',
  tooManyAttemptsStaff: 'अभी आवाज़ से काम नहीं हो पा रहा है। कृपया लिखकर दर्ज करें।',
  uploading: 'आपकी आवाज़ को लिखा जा रहा है…',
  recordingStarted: 'रिकॉर्ड हो रहा है। अब बोलें। रोकने के लिए बटन फिर से दबाएँ।',
  transcriptReady: 'आपकी बात लिख दी गई है। कृपया उसे जाँचें।',
  insecureContext: 'इस कनेक्शन पर माइक नहीं चल सकता। कृपया लिखकर जवाब दें।',
  unsupported: 'इस डिवाइस पर यहाँ आवाज़ रिकॉर्ड नहीं हो सकती। कृपया लिखकर जवाब दें।',
  permissionDenied:
    'माइक बंद है। ब्राउज़र की सेटिंग में माइक की अनुमति दें, या लिखकर जवाब दें।',
  noDevice: 'कोई माइक नहीं मिला। कृपया लिखकर जवाब दें।',
  deviceBusy:
    'माइक किसी दूसरे ऐप में चल रहा है। उसे बंद करके फिर कोशिश करें, या लिखकर जवाब दें।',
  recordFailed: 'रिकॉर्डिंग नहीं हो पाई। कृपया फिर कोशिश करें, या लिखकर जवाब दें।',
  noSpeech:
    'हमें कोई शब्द सुनाई नहीं दिया। कृपया डिवाइस के पास बोलकर फिर कोशिश करें, या लिखकर जवाब दें।',
  tooLarge: 'रिकॉर्डिंग बहुत लंबी है। कृपया छोटा जवाब बोलें, या लिखकर जवाब दें।',
  unsupportedAudio: 'यह डिवाइस जिस तरह आवाज़ रिकॉर्ड करता है, वह हम नहीं ले सकते। कृपया लिखकर जवाब दें।',
  consentRequired: 'बोलकर जवाब देने के लिए पहले सहमति चाहिए। कृपया लिखकर जवाब दें।',
  voiceDisabled: 'बोलकर जवाब देना अभी बंद है। कृपया लिखकर जवाब दें।',
  notAllowed: 'इस प्रश्न का जवाब बोलकर नहीं दिया जा सकता। कृपया लिखकर जवाब दें।',
  rateLimited: 'बहुत ज़्यादा रिकॉर्डिंग हो गई हैं। कृपया लिखकर जवाब दें।',
  sttFailed: 'हम रिकॉर्डिंग को लिख नहीं पाए। कृपया फिर कोशिश करें, या लिखकर जवाब दें।',
  intakeExpired: 'इस फ़ॉर्म का समय समाप्त हो गया है। कृपया स्टाफ़ से मदद माँगें।',
  staffSignedOut: 'आप साइन आउट हो गए हैं। कृपया फिर से साइन इन करें।',
  network: 'सर्वर से संपर्क नहीं हो पाया। कृपया फिर कोशिश करें, या लिखकर जवाब दें।',
  generic: 'रिकॉर्डिंग में कुछ गड़बड़ हो गई। कृपया फिर कोशिश करें, या लिखकर जवाब दें।',
}

export function voiceStringsFor(lang: string | null | undefined): VoiceStrings {
  return lang === 'hi' ? VOICE_HI : VOICE_EN
}

/** 0:07, 1:00 */
export function formatSeconds(total: number): string {
  const safe = Math.max(0, Math.floor(total))
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, '0')}`
}
