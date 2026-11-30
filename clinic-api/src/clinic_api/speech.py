"""Fixed patient-facing lines in Hindi and Odia (read-back, emergency advice, SMS).

Hand-written, never model output: simple spoken words and the respectful form
(आप / ଆପଣ). Numbers stay as digits, which Sarvam TTS reads naturally.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from clinic_api.ai.lang import HINDI, ODIA

MONTHS = {
    HINDI: ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    ODIA: ["ଜାନୁଆରୀ", "ଫେବୃଆରୀ", "ମାର୍ଚ୍ଚ", "ଅପ୍ରେଲ", "ମେ", "ଜୁନ", "ଜୁଲାଇ", "ଅଗଷ୍ଟ", "ସେପ୍ଟେମ୍ବର", "ଅକ୍ଟୋବର", "ନଭେମ୍ବର", "ଡିସେମ୍ବର"],
}
WEEKDAYS = {  # Monday first, as date.weekday()
    HINDI: ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    ODIA: ["ସୋମବାର", "ମଙ୍ଗଳବାର", "ବୁଧବାର", "ଗୁରୁବାର", "ଶୁକ୍ରବାର", "ଶନିବାର", "ରବିବାର"],
}
RELATIVE_DAYS = {
    HINDI: {0: "आज", 1: "कल", 2: "परसों"},
    ODIA: {0: "ଆଜି", 1: "କାଲି", 2: "ପଅରଦିନ"},
}
DOCTOR_TITLE = {HINDI: "डॉक्टर", ODIA: "ଡାକ୍ତର"}


def speech_lang(lang: str | None) -> str:
    """Patient-facing lines exist in Hindi and Odia; anything else gets Hindi."""
    return ODIA if lang == ODIA else HINDI


def part_of_day(hour: int, lang: str) -> str:
    lang = speech_lang(lang)
    if hour < 12:
        return {HINDI: "सुबह", ODIA: "ସକାଳ"}[lang]
    if hour < 16:
        return {HINDI: "दोपहर", ODIA: "ମଧ୍ୟାହ୍ନ"}[lang]
    return {HINDI: "शाम", ODIA: "ସନ୍ଧ୍ୟା"}[lang]


def time_phrase(local: datetime, lang: str) -> str:
    """'सुबह 9 बजकर 15 मिनट' / 'ସକାଳ 9ଟା 15 ମିନିଟ'."""
    lang = speech_lang(lang)
    hour12 = local.hour % 12 or 12
    pod = part_of_day(local.hour, lang)
    if lang == ODIA:
        return f"{pod} {hour12}ଟା" + (f" {local.minute} ମିନିଟ" if local.minute else "")
    return f"{pod} {hour12} बजे" if not local.minute else f"{pod} {hour12} बजकर {local.minute} मिनट"


def date_phrase(day: date, today: date, lang: str) -> str:
    """'कल, मंगलवार 1 दिसंबर' (relative word only for today, tomorrow, day after)."""
    lang = speech_lang(lang)
    base = f"{WEEKDAYS[lang][day.weekday()]} {day.day} {MONTHS[lang][day.month - 1]}"
    rel = RELATIVE_DAYS[lang].get((day - today).days)
    return f"{rel}, {base}" if rel else base


def doctor_phrase(name_local: str, lang: str) -> str:
    return f"{DOCTOR_TITLE[speech_lang(lang)]} {name_local}"


def who(name: str | None, lang: str) -> str:
    """Respectful form of the patient's name: 'रूबी जी' / 'ରୁବି ଜୀ'."""
    name = (name or "").strip()
    if speech_lang(lang) == ODIA:
        return f"{name} ଜୀ" if name else "ଆପଣ"
    return f"{name} जी" if name else "आप"


def booking_say(
    *, lang: str, patient_name: str | None, token: int, doctor_local: str, start_local: datetime, today: date,
    already: bool = False,
) -> str:
    lang = speech_lang(lang)
    doc = doctor_phrase(doctor_local, lang)
    when = f"{date_phrase(start_local.date(), today, lang)}, {time_phrase(start_local, lang)}"
    person = who(patient_name, lang)
    if lang == ODIA:
        head = f"{person}ଙ୍କ ନାମ ଆଗରୁ ଲେଖା ହୋଇଛି।" if already else f"{person}ଙ୍କ ପାଇଁ ନାମ ଲେଖା ହୋଇଗଲା।"
        return f"{head} {doc}ଙ୍କୁ {when} ରେ ଦେଖାଇବେ। ଟୋକନ ନମ୍ବର {token}। ସମୟର ପନ୍ଦର ମିନିଟ ଆଗରୁ ଆସିବେ।"
    head = f"{person} का नंबर पहले से लगा हुआ है।" if already else f"{person} का नंबर लग गया है।"
    return f"{head} {doc} से {when} मिलना है। टोकन नंबर {token} है। समय से पंद्रह मिनट पहले आ जाइए।"


def upcoming_say(
    *, lang: str, patient_name: str | None, token: int, doctor_local: str, start_local: datetime, today: date
) -> str:
    lang = speech_lang(lang)
    doc = doctor_phrase(doctor_local, lang)
    when = f"{date_phrase(start_local.date(), today, lang)}, {time_phrase(start_local, lang)}"
    person = who(patient_name, lang)
    if lang == ODIA:
        return f"{person}: {when} ରେ {doc}ଙ୍କ ପାଖରେ ନାମ ଲେଖା ଅଛି, ଟୋକନ ନମ୍ବର {token}।"
    return f"{person}: {when} {doc} के पास नंबर लगा है, टोकन नंबर {token}।"


EMERGENCY_SAY = {
    HINDI: "कृपया देर मत कीजिए। अभी तुरंत नज़दीकी अस्पताल की इमरजेंसी में जाइए, या 108 पर फ़ोन कीजिए। "
    "इस तकलीफ़ के लिए हम फ़ोन पर नंबर नहीं लगा सकते।",
    ODIA: "ଦୟାକରି ଡେରି କରନ୍ତୁ ନାହିଁ। ଏବେ ତୁରନ୍ତ ନିକଟତମ ହସ୍ପିଟାଲର ଜରୁରୀକାଳୀନ ବିଭାଗକୁ ଯାଆନ୍ତୁ, କିମ୍ବା 108 ରେ ଫୋନ କରନ୍ତୁ। "
    "ଏହି ସମସ୍ୟା ପାଇଁ ଆମେ ଫୋନରେ ସମୟ ଦେଇପାରିବୁ ନାହିଁ।",
}
NO_SLOTS_SAY = {
    HINDI: "माफ़ कीजिए, अगले तीन दिन में कोई समय खाली नहीं है। कृपया कल फिर फ़ोन कीजिए।",
    ODIA: "କ୍ଷମା କରିବେ, ଆଗାମୀ ତିନି ଦିନରେ କୌଣସି ସମୟ ଖାଲି ନାହିଁ। ଦୟାକରି କାଲି ପୁଣି ଫୋନ କରନ୍ତୁ।",
}
NO_PRESCRIPTION_SAY = {
    HINDI: "आपकी दवा की पर्ची अभी हमारे पास नहीं है।",
    ODIA: "ଆପଣଙ୍କ ଔଷଧ ପର୍ଚ୍ଚି ଏବେ ଆମ ପାଖରେ ନାହିଁ।",
}
PRESCRIPTION_INTRO = {
    HINDI: "डॉक्टर ने आपके लिए यह लिखा है।",
    ODIA: "ଡାକ୍ତର ଆପଣଙ୍କ ପାଇଁ ଏହା ଲେଖିଛନ୍ତି।",
}
QUESTION_LOGGED_SAY = {
    HINDI: "आपका सवाल डॉक्टर के पास भेज दिया है। अगली बार दिखाने आएँ तो डॉक्टर से भी पूछ लीजिए।",
    ODIA: "ଆପଣଙ୍କ ପ୍ରଶ୍ନ ଡାକ୍ତରଙ୍କ ପାଖକୁ ପଠାଇ ଦିଆଗଲା। ପରଥର ଦେଖାଇବାକୁ ଆସିଲେ ଡାକ୍ତରଙ୍କୁ ମଧ୍ୟ ପଚାରନ୍ତୁ।",
}


def local_dt(utc: datetime, tz: str) -> datetime:
    return utc.astimezone(ZoneInfo(tz))


def booking_sms(
    *, lang: str, hospital: str, patient_name: str | None, token: int, doctor_local: str, start_local: datetime
) -> str:
    lang = speech_lang(lang)
    day = f"{start_local.day} {MONTHS[lang][start_local.month - 1]}"
    hhmm = f"{start_local.hour % 12 or 12}:{start_local.minute:02d}"
    pod = part_of_day(start_local.hour, lang)
    doc = doctor_phrase(doctor_local, lang)
    person = who(patient_name, lang)
    if lang == ODIA:
        return f"{hospital}: {person}, ଟୋକନ ନମ୍ବର {token}। {doc}, {day}, {pod} {hhmm}। ପନ୍ଦର ମିନିଟ ଆଗରୁ ଆସିବେ।"
    return f"{hospital}: {person}, टोकन नंबर {token}। {doc}, {day}, {pod} {hhmm}। पंद्रह मिनट पहले आइए।"


# --- Post-visit line (M7) -----------------------------------------------------
# The phone agent's greeting comes from here (pre-call), so the caller is greeted by
# name and offered the menu without the model composing anything.
RECORDING_NOTICE = "यह कॉल रिकॉर्ड हो सकती है, और आपकी जानकारी सिर्फ़ आपके इलाज के लिए इस्तेमाल होगी।"


def greeting_say(*, status: str, hospital: str, caller_name: str | None, rx_name: str | None) -> str:
    """Hindi greeting (the first agent speaks Hindi; Odia callers are handed over)."""
    hello = f"नमस्ते {caller_name} जी" if caller_name else "नमस्ते"
    if status != "post_visit":
        return f"{hello}, {hospital} में आपका स्वागत है। {RECORDING_NOTICE} बताइए, आपको क्या तकलीफ़ है?"
    whose = "आपकी" if not rx_name or rx_name == caller_name else f"{rx_name} जी की"
    return (f"{hello}, {hospital} में आपका स्वागत है। {RECORDING_NOTICE} {whose} दवा की पर्ची हमारे पास है। "
            "क्या आप पर्ची फिर से सुनना चाहते हैं, डॉक्टर से कुछ पूछना चाहते हैं, या नया नंबर लगवाना है?")


def prescription_intro(name: str | None, lang: str) -> str:
    """'रूबी जी के लिए डॉक्टर ने यह लिखा है।'"""
    if not name:
        return PRESCRIPTION_INTRO[speech_lang(lang)]
    if speech_lang(lang) == ODIA:
        return f"{name} ଜୀଙ୍କ ପାଇଁ ଡାକ୍ତର ଏହା ଲେଖିଛନ୍ତି।"
    return f"{name} जी के लिए डॉक्टर ने यह लिखा है।"


def whose_prescription(names: list[str], lang: str) -> str:
    listed = ", ".join(names)
    if speech_lang(lang) == ODIA:
        return f"କାହାର ପର୍ଚ୍ଚି ଶୁଣିବେ? {listed}, କାହାର?"
    return f"किसकी पर्ची सुननी है? {listed}, किसकी?"


def answer_from_record(answer: str, lang: str) -> str:
    """An answer the phone line found in the saved prescription, said as such."""
    if speech_lang(lang) == ODIA:
        return f"ପର୍ଚ୍ଚିରେ ଲେଖା ଅଛି: {answer} ଆଉ କିଛି ପଚାରିବାକୁ ଅଛି?"
    return f"पर्ची में लिखा है: {answer} और कुछ पूछना है?"


# --- Doctor's reply (T7.3) --------------------------------------------------------

def reply_call_say(*, name: str | None, hospital: str, question: str, reply: str, lang: str) -> str:
    """What the reply call says first: who is calling, the patient's question, the doctor's answer."""
    if speech_lang(lang) == ODIA:
        hello = f"ନମସ୍କାର {name} ଜୀ" if name else "ନମସ୍କାର"
        return (f"{hello}, {hospital} ରୁ ଫୋନ କରାଯାଉଛି। ଆପଣ ଡାକ୍ତରଙ୍କୁ ପଚାରିଥିଲେ: {question} "
                f"ଡାକ୍ତର ଏହି ଉତ୍ତର ପଠାଇଛନ୍ତି: {reply} ଆଉ ଥରେ ଶୁଣିବେ କି?")
    hello = f"नमस्ते {name} जी" if name else "नमस्ते"
    return (f"{hello}, {hospital} से फ़ोन है। आपने डॉक्टर से पूछा था: {question} "
            f"डॉक्टर ने यह जवाब भेजा है: {reply} क्या आप इसे फिर से सुनना चाहते हैं?")


def reply_sms(*, name: str | None, hospital: str, reply: str, lang: str) -> str:
    if speech_lang(lang) == ODIA:
        return f"{hospital}: {name + ' ଜୀ, ' if name else ''}ଆପଣଙ୍କ ପ୍ରଶ୍ନର ଡାକ୍ତରଙ୍କ ଉତ୍ତର: {reply}"
    return f"{hospital}: {name + ' जी, ' if name else ''}आपके सवाल पर डॉक्टर का जवाब: {reply}"
