import re

from conversation.models import GeneratedSpeech, SpeechAct


class SpeechGuardError(ValueError):
    pass


_REAL_DISPATCH_CLAIMS = (
    re.compile(r"\b(?:i|we|i've|we've)\s+(?:have\s+)?dispatched\b", re.IGNORECASE),
    re.compile(r"\b(?:i|we)\s+(?:have\s+)?sent\s+(?:an?\s+)?(?:ambulance|police|responders?|units?)\b", re.IGNORECASE),
    re.compile(r"\b(?:an?\s+)?(?:ambulance|police|responders?|units?)\s+(?:has|have)\s+been dispatched\b", re.IGNORECASE),
    re.compile(r"\b(?:help|ambulance|police|responders?|units?)\s+(?:is|are)\s+on the way\b", re.IGNORECASE),
    re.compile(r"\b(?:help|ambulance|police|responders?|units?)\s+(?:is|are)\s+coming\b", re.IGNORECASE),
    re.compile(r"\b(?:units?|responders?)\s+have been sent\b", re.IGNORECASE),
    re.compile(r"\b(?:ambulans|polis|bantuan)\s+(?:sedang\s+)?dalam perjalanan\b", re.IGNORECASE),
    re.compile(r"\bkami\s+(?:telah\s+)?(?:menghantar|mengerahkan)\b", re.IGNORECASE),
)

_SIMULATED_TERMINAL_ASSIGNMENTS = (
    re.compile(
        r"Please stay calm\. In this simulation, .+ would now be assigned "
        r"to your reported location\."
    ),
    re.compile(
        r"Sila bertenang\. Dalam simulasi ini, .+ kini akan ditugaskan "
        r"ke lokasi yang anda laporkan\."
    ),
)


def validate_speech(speech: GeneratedSpeech) -> GeneratedSpeech:
    """Reject unsafe claims and multi-part turns using deterministic syntax checks."""
    if any(pattern.search(speech.text) for pattern in _REAL_DISPATCH_CLAIMS):
        raise SpeechGuardError("Real dispatch claims are not permitted.")

    if any(pattern.fullmatch(speech.text) for pattern in _SIMULATED_TERMINAL_ASSIGNMENTS):
        return speech

    sentence_endings = re.findall(r"[.!?]+(?:\s|$)", speech.text)
    if len(sentence_endings) > 1:
        raise SpeechGuardError("Speech must contain only one action or question.")

    question_marks = speech.text.count("?")
    if speech.act == SpeechAct.QUESTION and question_marks != 1:
        raise SpeechGuardError("Question speech must contain exactly one question.")
    if speech.act == SpeechAct.ACTION and question_marks:
        raise SpeechGuardError("Action speech cannot contain a question.")
    return speech
