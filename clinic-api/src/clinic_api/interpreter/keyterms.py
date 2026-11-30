"""Recognition hints for Sarvam STT (saaras:v4 accepts at most 50 key terms):
common symptoms, body parts and medicine words a clinic conversation uses."""

KEYTERMS_LIMIT = 50

KEYTERMS = [
    # English
    "pain", "fever", "cough", "cold", "throat", "sore throat", "stomach", "stomach ache", "headache", "chest",
    "vomiting", "loose motion", "diarrhoea", "dizziness", "swelling", "inflammation", "tonsils", "infection",
    "tablet", "capsule", "syrup", "injection", "blood pressure", "sugar", "probiotic", "antibiotic",
    "before food", "after food", "twice daily", "three times a day",
    # Hindi
    "दर्द", "बुखार", "खांसी", "जुकाम", "गला", "गले में दर्द", "पेट", "पेट दर्द", "सिरदर्द", "छाती",
    "उल्टी", "दस्त", "चक्कर", "सूजन", "गोली", "दवा", "खाना खाने के बाद", "खाना खाने से पहले",
    # Odia
    "ଯନ୍ତ୍ରଣା", "ଜ୍ୱର",
]

assert len(KEYTERMS) <= KEYTERMS_LIMIT, "Sarvam accepts at most 50 key terms"
