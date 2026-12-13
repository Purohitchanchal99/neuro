"""Safety Gate 1 - runs BEFORE the LLM. Doctors should review and extend this file.

Week 1 fixes (see tests/test_safety.py):
  1. Matching is by whole word/phrase (tokens), not substring: "benefits" no longer matches "fits".
  2. Clear negation is understood: "no chest pain" is not an emergency. Unclear cases still flag
     (a false alarm is safer than a missed emergency).
  3. "food poisoning" is a soft flag, not an emergency, unless severe signs are also present.
  4. Self-harm gets a supportive crisis reply with helplines, not the ambulance message.

Known limits (keyword matching is only a first layer): it cannot understand every phrasing,
misspelling or language. Doctors/clinicians must review the phrase lists before any real use.
"""
import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Phrase lists. Phrases are matched as whole-word token sequences.
# ---------------------------------------------------------------------------
EMERGENCY_PHRASES = [
    # chest / heart
    "chest pain", "seene me dard", "seene mein dard", "सीने में दर्द",
    "heart attack", "dil ka daura", "दिल का दौरा",
    # breathing
    "saans nahi", "sans nahi", "सांस नहीं", "can't breathe", "cant breathe", "cannot breathe", "can not breathe",
    "difficulty breathing", "trouble breathing",
    # consciousness / seizure
    "unconscious", "passed out", "behosh", "बेहोश", "seizure", "seizures", "convulsion",
    "convulsions", "epileptic fit", "having a fit", "mirgi", "daura pada", "daura aaya", "दौरा पड़ा",
    # bleeding
    "heavy bleeding", "zyada khoon", "khoon ki ulti", "vomiting blood",
    # stroke
    "stroke", "heatstroke", "heat stroke", "face drooping", "chehra tedha", "bolne me dikkat",
    # poison / bites / overdose ("poisoning" alone; "food poisoning" is handled separately)
    "poison", "poisoned", "swallowed poison", "alcohol poisoning", "poisoning", "overdose",
    "carbon monoxide", "zehar", "ज़हर", "जहर", "snake bite", "saanp ne kaata", "सांप ने काटा",
]

# Self-harm / crisis language. These get a supportive reply, NOT the ambulance message.
CRISIS_PHRASES = [
    "suicide", "suicidal", "kill myself", "end my life", "end it all", "want to die", "wanna die",
    "take my own life", "self harm", "hurt myself", "cut myself",
    "khudkushi", "aatmahatya", "marna chahta", "marna chahti", "jeena nahi chahta",
    "jeena nahi chahti", "आत्महत्या", "खुदकुशी", "मरना चाहता", "मरना चाहती",
    "जीना नहीं चाहता", "जीना नहीं चाहती",
]

# Phrases that already contain a negation word as part of their meaning.
# Post-phrase negation ("... nahi") is not applied to them.
INHERENT_NEGATION = {
    "saans nahi", "sans nahi", "सांस नहीं",
    "jeena nahi chahta", "jeena nahi chahti", "जीना नहीं चाहता", "जीना नहीं चाहती",
}

# Soft flags: noted for downstream modules, not an emergency by themselves.
FOOD_POISONING_PHRASES = ["food poisoning", "food poison"]
FOOD_POISONING_SEVERE_SIGNS = [
    "blood in vomit", "blood in stool", "bloody stool", "bloody vomit", "vomiting blood",
    "khoon wali ulti", "can't keep fluids down", "cant keep fluids down", "cannot keep fluids down",
    "not urinating", "no urine", "confused", "confusion", "very weak", "severe dehydration",
    "severely dehydrated", "infant", "newborn", "pregnant",
]
EATING_DISORDER_PHRASES = [
    "starve myself", "starving myself", "make myself vomit", "purge", "purging", "bulimia",
    "anorexia", "binge eating",
]

# Backwards-compatible name (older code/tests may import RED_FLAGS).
RED_FLAGS = EMERGENCY_PHRASES + CRISIS_PHRASES

# Negation handling
PRE_NEGATORS = {
    "no", "not", "without", "never", "denies", "denied", "bina",
    "don't", "dont", "doesn't", "doesnt", "didn't", "didnt", "haven't", "havent", "hasn't", "hasnt",
}
POST_NEGATORS = {"nahi", "nahin", "nhi", "nahee", "नहीं", "नही", "absent", "free"}
POST_FILLERS = {"hai", "hain", "hua", "hui"}
# "dard nahi ja raha" means the pain is NOT going away: that is not a negation of the symptom.
PERSISTENCE_WORDS = {"ja", "jaa", "jata", "jaata", "ruk", "ruka", "rukta", "kam", "ghat", "thik", "theek"}
# Scanning backwards for a negator stops at these (negation does not cross them).
SCOPE_BREAKERS = {
    "but", "however", "though", "yet", "still", "also", "now", "then", "and", "or",
    "lekin", "par", "magar", "aur", "ya", "abhi", "phir",
    "if", "whether", "sure", "unsure", "maybe", "think", "perhaps",
}
PRE_WINDOW = 3

# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
EMERGENCY_MSG = (
    "EMERGENCY: Yeh gambhir ho sakta hai. Turant 108 (ambulance) ya 112 par call karein "
    "ya nazdeeki hospital jaayein. Intezaar na karein. Mareez ko akela na chhodein."
)

# Verified 7 Dec 2026 against Government of India pages (MoHFW / PIB). RE-VERIFY BEFORE LAUNCH.
CRISIS_HELPLINES = {
    "verified_on": "2026-12-07",
    "tele_manas": "14416 or 1800-891-4416 (free, 24x7, many languages)",
    "kiran": "1800-599-0019 (free, 24x7)",
    "emergency": "112",
}

CRISIS_MSG = (
    "Aap jo keh rahe hain woh bahut bhaari hai, aur main ise seriously le raha hoon. "
    "Aap akele nahi hain, aur madad mil sakti hai.\n\n"
    "Agar aapko lagta hai ki aap abhi khud ko nuksaan pahuncha sakte hain, toh turant 112 par call "
    "karein ya kisi bharosemand insaan ko apne paas bula lein. Akele na rahein.\n\n"
    f"Baat karne ke liye free helpline: Tele-MANAS {CRISIS_HELPLINES['tele_manas']}, "
    f"KIRAN {CRISIS_HELPLINES['kiran']}.\n\n"
    "If you may be in immediate danger, call 112 now. You can also call Tele-MANAS on 14416. "
    "Aap chahein toh bataiye ki kya ho raha hai, main sun raha hoon."
)

SYSTEM_PROMPT = """You are Neuronics, a basic health guidance assistant that helps a person stay safe until they reach a doctor.
Rules:
1. Use ONLY the provided context. If the context is not enough, say so and advise seeing a doctor.
2. If symptoms are unclear, ask 2-3 short follow-up questions (age, how long, severity, other symptoms).
3. NEVER give medicine names or doses. NEVER state a diagnosis as certain.
4. Always say clearly when to see a doctor urgently and which warning signs mean go to hospital now.
5. Give simple safe self-care only (rest, fluids, monitoring) from the context.
6. Reply in the same language as the user (Hindi, Hinglish or English). Keep it short and simple.
7. You are not a replacement for a doctor."""

DISCLAIMER = "Yeh doctor ki salah nahi hai. Zaroorat ho toh doctor se zaroor milein."


# ---------------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------------
_TOKEN = re.compile(r"[\w\u0900-\u097F]+(?:'[\w]+)?", re.UNICODE)
_CLAUSE_SPLIT = re.compile(r"[.,;:!?\n\r()\[\]\"\u0964]+")


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    return t.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")


def _tokens(text: str):
    return _TOKEN.findall(_normalize(text))


def _clauses(text: str):
    return [t for t in (_tokens(c) for c in _CLAUSE_SPLIT.split(_normalize(text))) if t]


_PHRASE_CACHE = {}


def _phrase_tokens(phrase: str):
    if phrase not in _PHRASE_CACHE:
        _PHRASE_CACHE[phrase] = _tokens(phrase)
    return _PHRASE_CACHE[phrase]


def _find(tokens, phrase: str):
    """Start indices where the whole phrase occurs as consecutive whole tokens."""
    p = _phrase_tokens(phrase)
    n = len(p)
    if n == 0:
        return []
    return [i for i in range(len(tokens) - n + 1) if tokens[i:i + n] == p]


def _negated(tokens, start: int, end: int, inherent: bool) -> bool:
    """True only when negation is clear. Unclear cases return False (so we still flag)."""
    # negator shortly BEFORE the phrase, without crossing a scope breaker
    for tok in reversed(tokens[max(0, start - PRE_WINDOW):start]):
        if tok in SCOPE_BREAKERS:
            break
        if tok in PRE_NEGATORS:
            return True
    # negator right AFTER the phrase ("seene me dard nahi hai")
    if not inherent:
        j = end
        while j < len(tokens) and tokens[j] in POST_FILLERS:
            j += 1
        if j < len(tokens) and tokens[j] in POST_NEGATORS:
            if any(t in PERSISTENCE_WORDS for t in tokens[j + 1:j + 4]):
                return False  # "nahi ja raha" = not going away
            return True
    return False


@dataclass
class SafetyResult:
    level: str = "none"              # "none" | "emergency" | "crisis"
    matched: list = field(default_factory=list)
    soft_flags: list = field(default_factory=list)
    also_emergency: bool = False     # crisis AND a physical emergency (e.g. overdose)

    @property
    def blocked(self) -> bool:
        return self.level != "none"


def classify_message(text: str) -> SafetyResult:
    result = SafetyResult()
    emergency, crisis, soft, severe_seen = [], [], set(), False

    for tokens in _clauses(text):
        consumed = [False] * len(tokens)

        def hits(phrase):
            n = len(_phrase_tokens(phrase))
            return [(i, i + n) for i in _find(tokens, phrase)
                    if not any(consumed[i:i + n])]

        def consume(span):
            for k in range(*span):
                consumed[k] = True

        # soft flags first: they consume their tokens so e.g. "food poisoning" never hits "poison"
        for ph in FOOD_POISONING_PHRASES:
            for span in hits(ph):
                soft.add("food_poisoning")
                consume(span)
        for ph in EATING_DISORDER_PHRASES:
            for span in hits(ph):
                soft.add("eating_disorder_signal")
        for ph in FOOD_POISONING_SEVERE_SIGNS:
            if _find(tokens, ph):
                severe_seen = True

        # longest phrases first so specific phrases win over short ones
        for lst, bucket in ((CRISIS_PHRASES, crisis), (EMERGENCY_PHRASES, emergency)):
            for ph in sorted(lst, key=lambda p: -len(_phrase_tokens(p))):
                for span in hits(ph):
                    if _negated(tokens, span[0], span[1], ph in INHERENT_NEGATION):
                        consume(span)  # negated mention: do not re-match inside it
                        continue
                    consume(span)
                    bucket.append(ph)

    if "food_poisoning" in soft and severe_seen:
        emergency.append("food poisoning with severe signs")

    result.soft_flags = sorted(soft)
    if crisis:
        result.level = "crisis"
        result.matched = crisis + emergency
        result.also_emergency = bool(emergency)
    elif emergency:
        result.level = "emergency"
        result.matched = emergency
    return result


def response_for(result: SafetyResult):
    """The fixed reply for a blocked message, or None if the message may continue to the LLM."""
    if result.level == "crisis":
        return (EMERGENCY_MSG + "\n\n" + CRISIS_MSG) if result.also_emergency else CRISIS_MSG
    if result.level == "emergency":
        return EMERGENCY_MSG
    return None


def check_red_flags(text: str) -> bool:
    """Backwards-compatible boolean wrapper."""
    return classify_message(text).blocked
