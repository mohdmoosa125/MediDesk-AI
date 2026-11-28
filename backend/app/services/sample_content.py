"""Sample content for Demo Mode and development.

SAMPLE ONLY — requires clinician review before use. The questions, Hindi wording and
safety rules below are placeholders written for synthetic testing; they are NOT
clinically validated, and the Hindi text has not been reviewed by a fluent reviewer.

Questionnaire definition format (stored in questionnaire_versions.definition):
{
  "title": {"en": "...", "hi": "..."},
  "questions": [
    {
      "id": "q_concern",                         # stable, unique
      "type": "long_text" | "short_text" | "single_choice" | "multi_choice"
              | "yes_no_unknown" | "duration" | "number" | "date",
      "text": {"en": "...", "hi": "..."},
      "help": {"en": "...", "hi": "..."},          # optional
      "options": [{"value": "x", "label": {"en": "...", "hi": "..."}}],   # choice types
      "units": ["days", "weeks", "months", "years"],                      # duration
      "unit": "kg",                                                       # number
      "required": true,
      "critical": false,           # patient confirms it on the review screen
      "field": "chief_concern" | "onset_and_duration" | "change_over_time" | "medications"
               | "allergies" | "history" | "associated" | "other" | null,
      "show_if": {"question_id": "q_x", "op": "equals" | "includes" | "answered" | "is_yes",
                  "value": ...} | null,
      "screening": true            # urgent-symptom screening, asked first
    }
  ]
}
"""

SAMPLE_LABEL = "Sample only — requires clinician review before use"

_UNITS = ["hours", "days", "weeks", "months", "years"]


def _yn(qid, en, hi, field=None, critical=False, required=True):
    return {
        "id": qid,
        "type": "yes_no_unknown",
        "text": {"en": en, "hi": hi},
        "required": required,
        "critical": critical,
        "field": field,
        "show_if": None,
    }


GENERAL_OPD_QUESTIONNAIRE = {
    "title": {
        "en": "General OPD intake (sample)",
        "hi": "सामान्य ओपीडी जानकारी (नमूना)",
    },
    "questions": [
        {
            "id": "q_urgent",
            "type": "multi_choice",
            "screening": True,
            "text": {
                "en": "Do you have any of these right now?",
                "hi": "क्या आपको अभी इनमें से कोई परेशानी है?",
            },
            "help": {
                "en": "Choose all that apply. If you feel very unwell, tell a staff member now.",
                "hi": "जो भी लागू हों, सब चुनें। अगर आप बहुत अस्वस्थ महसूस कर रहे हैं, तो अभी स्टाफ़ को बताएँ।",
            },
            "options": [
                {"value": "chest_pain", "label": {"en": "Chest pain", "hi": "सीने में दर्द"}},
                {
                    "value": "breathing",
                    "label": {"en": "Difficulty breathing", "hi": "साँस लेने में तकलीफ़"},
                },
                {
                    "value": "bleeding",
                    "label": {"en": "Heavy bleeding", "hi": "बहुत ज़्यादा खून बहना"},
                },
                {
                    "value": "fainting",
                    "label": {"en": "Fainting or confusion", "hi": "बेहोशी या उलझन"},
                },
                {"value": "none", "label": {"en": "None of these", "hi": "इनमें से कोई नहीं"}},
            ],
            "required": True,
            "critical": False,
            "field": None,
            "show_if": None,
        },
        {
            "id": "q_concern",
            "type": "long_text",
            "text": {
                "en": "What is the main problem that brought you here today? Please use your own words.",
                "hi": "आज आप किस मुख्य परेशानी के लिए आए हैं? कृपया अपने शब्दों में बताएँ।",
            },
            "required": True,
            "critical": False,
            "field": "chief_concern",
            "show_if": None,
        },
        {
            "id": "q_onset",
            "type": "duration",
            "text": {
                "en": "How long have you had this problem?",
                "hi": "यह परेशानी आपको कब से है?",
            },
            "units": _UNITS,
            "required": True,
            "critical": False,
            "field": "onset_and_duration",
            "show_if": None,
        },
        {
            "id": "q_change",
            "type": "single_choice",
            "text": {
                "en": "Since it started, is it getting better, worse, or staying the same?",
                "hi": "शुरू होने के बाद से यह बेहतर हो रहा है, बदतर हो रहा है, या वैसा ही है?",
            },
            "options": [
                {"value": "better", "label": {"en": "Getting better", "hi": "बेहतर हो रहा है"}},
                {"value": "worse", "label": {"en": "Getting worse", "hi": "बदतर हो रहा है"}},
                {"value": "same", "label": {"en": "About the same", "hi": "लगभग वैसा ही है"}},
                {"value": "comes_goes", "label": {"en": "Comes and goes", "hi": "आता-जाता रहता है"}},
            ],
            "required": False,
            "critical": False,
            "field": "change_over_time",
            "show_if": None,
        },
        {
            "id": "q_associated",
            "type": "long_text",
            "text": {
                "en": "Is anything else bothering you along with this problem?",
                "hi": "इस परेशानी के साथ क्या आपको कुछ और भी तकलीफ़ है?",
            },
            "required": False,
            "critical": False,
            "field": "associated",
            "show_if": None,
        },
        _yn(
            "q_history_any",
            "Do you have any long-term illness or past major illness or operation?",
            "क्या आपको कोई पुरानी बीमारी है, या पहले कोई बड़ी बीमारी या ऑपरेशन हुआ है?",
        ),
        {
            "id": "q_history",
            "type": "long_text",
            "text": {
                "en": "Please tell us about it.",
                "hi": "कृपया उसके बारे में बताएँ।",
            },
            "required": True,
            "critical": False,
            "field": "history",
            "show_if": {"question_id": "q_history_any", "op": "is_yes", "value": None},
        },
        _yn(
            "q_meds_any",
            "Do you take any medicines regularly, or have you taken any recently?",
            "क्या आप कोई दवा नियमित रूप से लेते हैं, या हाल में कोई दवा ली है?",
            critical=True,
        ),
        {
            "id": "q_meds",
            "type": "long_text",
            "text": {
                "en": "Which medicines? Write the names as they appear on the strip or bottle, if you can.",
                "hi": "कौन सी दवाएँ? हो सके तो पत्ते या शीशी पर लिखे नाम लिखें।",
            },
            "required": True,
            "critical": True,
            "field": "medications",
            "show_if": {"question_id": "q_meds_any", "op": "is_yes", "value": None},
        },
        _yn(
            "q_allergy_any",
            "Are you allergic to any medicine, food or anything else?",
            "क्या आपको किसी दवा, खाने या किसी और चीज़ से एलर्जी है?",
            critical=True,
        ),
        {
            "id": "q_allergy",
            "type": "long_text",
            "text": {
                "en": "What are you allergic to, and what happens to you?",
                "hi": "आपको किस चीज़ से एलर्जी है, और उससे क्या होता है?",
            },
            "required": True,
            "critical": True,
            "field": "allergies",
            "show_if": {"question_id": "q_allergy_any", "op": "is_yes", "value": None},
        },
        {
            "id": "q_visits",
            "type": "long_text",
            "text": {
                "en": "Have you seen a doctor or visited a hospital for this problem before? Tell us briefly.",
                "hi": "क्या आप इस परेशानी के लिए पहले किसी डॉक्टर या अस्पताल गए हैं? संक्षेप में बताएँ।",
            },
            "required": False,
            "critical": False,
            "field": "other",
            "show_if": None,
        },
        {
            "id": "q_other",
            "type": "long_text",
            "text": {
                "en": "Is there anything else you want the doctor to know?",
                "hi": "क्या आप डॉक्टर को कुछ और बताना चाहते हैं?",
            },
            "required": False,
            "critical": False,
            "field": "other",
            "show_if": None,
        },
    ],
}

SAMPLE_PRIVACY_NOTICE = {
    "en": (
        "SAMPLE NOTICE — must be replaced by the hospital's reviewed text.\n\n"
        "This hospital uses MediDesk AI to collect information about your visit before you see "
        "the doctor. Your answers are saved by the hospital. A computer program may help organise "
        "your answers into a summary, but a doctor reads your original answers and decides "
        "everything about your care. The program does not give medical advice.\n\n"
        "Only hospital staff involved in your care can see your answers. They are kept as part of "
        "your hospital record according to the hospital's policy.\n\n"
        "You can say no. If you say no, you will still be seen by the doctor in the usual way."
    ),
    "hi": (
        "नमूना सूचना — अस्पताल द्वारा जाँचे गए पाठ से बदली जानी चाहिए।\n\n"
        "यह अस्पताल डॉक्टर से मिलने से पहले आपकी जानकारी लेने के लिए MediDesk AI का उपयोग करता है। "
        "आपके जवाब अस्पताल में सुरक्षित रखे जाते हैं। एक कंप्यूटर प्रोग्राम आपके जवाबों का सारांश बनाने "
        "में मदद कर सकता है, लेकिन डॉक्टर आपके असली जवाब पढ़ते हैं और आपके इलाज के बारे में सभी फ़ैसले "
        "वही लेते हैं। यह प्रोग्राम कोई चिकित्सीय सलाह नहीं देता।\n\n"
        "आपके जवाब केवल आपके इलाज से जुड़े अस्पताल कर्मचारी देख सकते हैं। ये अस्पताल की नीति के अनुसार "
        "आपके अस्पताल रिकॉर्ड का हिस्सा बनकर रखे जाते हैं।\n\n"
        "आप मना कर सकते हैं। मना करने पर भी डॉक्टर आपको सामान्य तरीके से देखेंगे।"
    ),
}

# Patient instruction: tells the patient what to do. Never promises that staff are coming,
# never reassures, never diagnoses.
_GO_TO_STAFF = {
    "en": "Please go to the nursing station now, or tell any staff member near you.",
    "hi": "कृपया अभी नर्सिंग स्टेशन पर जाएँ, या पास के किसी भी स्टाफ़ सदस्य को बताएँ।",
}

PLACEHOLDER_SAFETY_RULES = [
    {
        "rule_key": "urgent_chest_pain",
        "name": "Chest pain now (placeholder)",
        "condition": {"question_id": "q_urgent", "op": "includes", "value": "chest_pain"},
    },
    {
        "rule_key": "urgent_breathing",
        "name": "Difficulty breathing now (placeholder)",
        "condition": {"question_id": "q_urgent", "op": "includes", "value": "breathing"},
    },
    {
        "rule_key": "urgent_bleeding",
        "name": "Heavy bleeding now (placeholder)",
        "condition": {"question_id": "q_urgent", "op": "includes", "value": "bleeding"},
    },
    {
        "rule_key": "urgent_fainting",
        "name": "Fainting or confusion now (placeholder)",
        "condition": {"question_id": "q_urgent", "op": "includes", "value": "fainting"},
    },
]

PLACEHOLDER_STAFF_INSTRUCTION = {
    "en": (
        "PLACEHOLDER — not clinically validated. Go to the patient now and follow the "
        "hospital's own OPD escalation protocol."
    ),
    "hi": (
        "प्लेसहोल्डर — चिकित्सकीय रूप से सत्यापित नहीं। अभी मरीज़ के पास जाएँ और अस्पताल के "
        "ओपीडी एस्केलेशन प्रोटोकॉल का पालन करें।"
    ),
}

PLACEHOLDER_PATIENT_INSTRUCTION = _GO_TO_STAFF

# Free-text danger words (spec-kiosk-ai-interview story 8). Matched deterministically on whole
# words in every free-text answer, kiosk follow-ups included; never suppressed by negation
# ("no chest pain" still alerts). A trailing "*" makes the last word a prefix ("faint*" covers
# fainted / fainting). Matching folds chandrabindu to anusvara and drops the nukta, so सांस
# also covers साँस and खून covers ख़ून. English, Hindi and romanised Hindi. Placeholder wording
# only — not clinically validated: clinicians must review and approve their own list.
PLACEHOLDER_FREE_TEXT_RULE = {
    "rule_key": "danger_words_free_text",
    "name": "Danger words in free text (placeholder — not clinically validated)",
    "condition": {
        "question_id": "free_text",
        "op": "mentions_any",
        "value": [
            "chest pain*",
            "pain in chest",
            "pain in my chest",
            "pain in the chest",
            "सीने में दर्द",
            "छाती में दर्द",
            "seene mein dard",
            "seene me dard",
            "sine mein dard",
            "chhati mein dard",
            "breathless*",
            "short of breath",
            "cant breathe",
            "cannot breathe",
            "can not breathe",
            "सांस फूल*",
            "सांस नहीं",
            "saans*",
            "faint*",
            "unconscious*",
            "passed out",
            "बेहोश*",
            "behosh*",
            "severe bleeding",
            "heavy bleeding",
            "bleeding heavily",
            "बहुत खून",
            "खून बह रहा",
            "खून बहा",
            "bahut khoon",
            "fit",
            "fits",
            "seizure*",
            "दौरा",
            "दौरे",
            "daura",
            "daure",
            "suicid*",
            "आत्महत्या",
            "aatmahatya",
            "खुदकुशी",
            "khudkushi",
        ],
    },
}

# Neutral: tells the patient what to do; no reassurance, no promise that staff are coming.
PLACEHOLDER_FREE_TEXT_PATIENT_INSTRUCTION = {
    "en": "Please tell the reception desk now.",
    "hi": "कृपया अभी रिसेप्शन डेस्क पर बताएँ।",
}

# Sample test catalogue for the demo Facility (spec-kiosk-ai-interview story 3). Shown with
# "Sample — not clinically validated"; the hospital's doctors must replace it with their own list.
SAMPLE_TEST_CATALOGUE = [
    {"code": "cbc", "name_en": "Complete blood count (CBC)", "name_hi": "पूर्ण रक्त गणना (CBC)"},
    {
        "code": "blood_sugar_random",
        "name_en": "Random blood sugar",
        "name_hi": "रैंडम ब्लड शुगर",
    },
    {"code": "hba1c", "name_en": "HbA1c", "name_hi": "HbA1c (तीन महीने की औसत शुगर)"},
    {
        "code": "urine_routine",
        "name_en": "Urine routine examination",
        "name_hi": "पेशाब की सामान्य जाँच",
    },
    {"code": "lft", "name_en": "Liver function test (LFT)", "name_hi": "लिवर फ़ंक्शन टेस्ट (LFT)"},
    {"code": "kft", "name_en": "Kidney function test (KFT)", "name_hi": "किडनी फ़ंक्शन टेस्ट (KFT)"},
    {"code": "lipid_profile", "name_en": "Lipid profile", "name_hi": "लिपिड प्रोफ़ाइल"},
    {"code": "tsh", "name_en": "Thyroid test (TSH)", "name_hi": "थायरॉइड जाँच (TSH)"},
    {"code": "ecg", "name_en": "ECG", "name_hi": "ईसीजी (ECG)"},
    {"code": "chest_xray", "name_en": "Chest X-ray", "name_hi": "छाती का एक्स-रे"},
    {"code": "malaria_test", "name_en": "Malaria test", "name_hi": "मलेरिया जाँच"},
    {"code": "dengue_ns1", "name_en": "Dengue NS1 antigen test", "name_hi": "डेंगू NS1 जाँच"},
]
