from enum import Enum
from types import MappingProxyType
from typing import Mapping

from pydantic import BaseModel, ConfigDict, Field, model_validator

from conversation.models import GeneratedSpeech, Language, SpeechAct
from conversation.speech import validate_speech


class ReviewStatus(str, Enum):
    PROTOTYPE_APPROVED = "prototype_approved"
    PROTOTYPE_REVIEW_REQUIRED = "prototype_review_required"


class TemplateMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    review_status: ReviewStatus
    prototype_review_required: bool


class CriticalTemplate(BaseModel):
    model_config = ConfigDict(frozen=True)

    template_id: str
    version: str = Field(pattern=r"^[1-9]\d*\.\d+\.\d+$")
    language: Language
    act: SpeechAct
    text: str = Field(min_length=1)
    terminal: bool = False
    metadata: TemplateMetadata

    @model_validator(mode="after")
    def enforce_language_review_metadata(self) -> "CriticalTemplate":
        requires_review = self.language == Language.MALAY
        if self.metadata.prototype_review_required != requires_review:
            raise ValueError("Template review metadata must match its language.")
        expected = (
            ReviewStatus.PROTOTYPE_REVIEW_REQUIRED
            if requires_review
            else ReviewStatus.PROTOTYPE_APPROVED
        )
        if self.metadata.review_status != expected:
            raise ValueError("Template review status must match its language.")
        return self

    def render(self, **values: str) -> GeneratedSpeech:
        speech = GeneratedSpeech(
            language=self.language,
            act=self.act,
            text=self.text.format(**values),
        )
        return validate_speech(speech)


_EN_METADATA = TemplateMetadata(
    review_status=ReviewStatus.PROTOTYPE_APPROVED,
    prototype_review_required=False,
)


def _en(
    template_id: str,
    act: SpeechAct,
    english: str,
    *,
    terminal: bool = False,
) -> CriticalTemplate:
    return CriticalTemplate(
        template_id=template_id,
        version="1.0.0",
        language=Language.ENGLISH,
        act=act,
        text=english,
        terminal=terminal,
        metadata=_EN_METADATA,
    )


_TEMPLATE_LIST = (
    _en(
        "system.training_greeting",
        SpeechAct.ACTION,
        "For this training simulation, please describe the emergency.",
    ),
    _en(
        "system.wait_for_rag",
        SpeechAct.ACTION,
        "Please wait while I check the relevant simulation guidance.",
    ),
    _en(
        "system.retrieval_clarification",
        SpeechAct.QUESTION,
        "What is the main emergency happening now?",
    ),
    _en(
        "system.provider_failure",
        SpeechAct.ACTION,
        "The simulation service is temporarily unavailable.",
    ),
    _en(
        "intake.caller_name",
        SpeechAct.QUESTION,
        "What is your name?",
    ),
    _en(
        "intake.caller_name.retry",
        SpeechAct.QUESTION,
        "Please tell me your name?",
    ),
    _en(
        "intake.exact_location",
        SpeechAct.QUESTION,
        "What is the exact location of the emergency?",
    ),
    _en(
        "intake.exact_location.retry",
        SpeechAct.QUESTION,
        "Please repeat the exact location?",
    ),
    _en(
        "location.confirm_candidate",
        SpeechAct.QUESTION,
        "Is {address} the correct emergency location?",
    ),
    _en(
        "location.repeat",
        SpeechAct.QUESTION,
        "Please state the emergency location again, including a nearby landmark or area?",
    ),
    _en(
        "intake.callback_number",
        SpeechAct.QUESTION,
        "What callback number can be used?",
    ),
    _en(
        "intake.callback_number.retry",
        SpeechAct.QUESTION,
        "Please repeat the callback number?",
    ),
    _en(
        "intake.blocked",
        SpeechAct.ACTION,
        "This simulation cannot continue without the required caller information.",
    ),
    _en(
        "intake.failure",
        SpeechAct.ACTION,
        "The caller information could not be recorded in this simulation.",
    ),
    _en(
        "terminal.simulated_agency_assignment",
        SpeechAct.ACTION,
        "Please stay calm. In this simulation, {agencies} would now be assigned to your reported location.",
        terminal=True,
    ),
    # Cardiac arrest (MED-001) — keeps question-branch behaviour.
    _en(
        "cardiac.check_response",
        SpeechAct.QUESTION,
        "Does the person respond when you speak to them?",
    ),
    _en(
        "cardiac.check_breathing",
        SpeechAct.QUESTION,
        "Is the person breathing normally?",
    ),
    _en(
        "cardiac.use_speakerphone",
        SpeechAct.ACTION,
        "Put your phone on speaker beside you.",
    ),
    _en(
        "cardiac.place_flat",
        SpeechAct.ACTION,
        "Lay the person flat on their back on a firm surface.",
    ),
    _en(
        "cardiac.position_hands",
        SpeechAct.ACTION,
        "Place the heel of one hand in the centre of the chest.",
    ),
    _en(
        "cardiac.start_compressions",
        SpeechAct.ACTION,
        "Push hard and fast in the centre of the chest.",
    ),
    _en(
        "cardiac.compressions_started",
        SpeechAct.QUESTION,
        "Have you started chest compressions?",
    ),
    # Building fire (FIR-001) — branch-aware, full sequence.
    _en(
        "fire.evacuate",
        SpeechAct.ACTION,
        "Leave the building now using clear stairs, not lifts.",
    ),
    _en(
        "fire.smoke",
        SpeechAct.ACTION,
        "Stay low beneath the smoke and move to the nearest safe exit.",
    ),
    _en(
        "fire.trapped",
        SpeechAct.ACTION,
        "Shelter in a room with a window away from smoke and close the door.",
    ),
    # Road traffic collision (TRA-001) — branch-aware, full sequence.
    _en(
        "road.traffic",
        SpeechAct.ACTION,
        "Move away from moving traffic if it is safe.",
    ),
    _en(
        "road.fuel",
        SpeechAct.ACTION,
        "Move away from any leaking fuel if it is safe.",
    ),
    _en(
        "road.casualty_movement",
        SpeechAct.ACTION,
        "Do not move an injured person unless there is immediate danger.",
    ),
    # Universal SOPs — linear essential actions + do-not warning.
    _en(
        "med002.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so have the patient stop all activity and sit or rest in the most comfortable position.",
    ),
    _en(
        "med002.step2",
        SpeechAct.ACTION,
        "Loosen tight clothing and keep them calm and upright if that helps them breathe.",
    ),
    _en(
        "med002.step3",
        SpeechAct.ACTION,
        "Do not let the patient drive themselves or lie flat, and tell me immediately if they become unconscious or stop breathing normally.",
    ),
    _en(
        "med003.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so have the patient stop all activity and sit or lie in the most comfortable position.",
    ),
    _en(
        "med003.step2",
        SpeechAct.ACTION,
        "Unlock the door and keep the caller on the line.",
    ),
    _en(
        "med003.step3",
        SpeechAct.ACTION,
        "Do not let the patient drive themselves, and tell me immediately if they become unconscious or stop breathing normally.",
    ),
    _en(
        "med004.step1",
        SpeechAct.ACTION,
        "This may be time-sensitive, so help is being arranged and keep the patient resting without food or drink.",
    ),
    _en(
        "med004.step2",
        SpeechAct.ACTION,
        "Tell me the last time someone saw them normal, or say unknown if you do not know.",
    ),
    _en(
        "med004.step3",
        SpeechAct.ACTION,
        "Keep them safe and comfortable, and tell me immediately if they vomit, become very drowsy, or stop breathing normally.",
    ),
    _en(
        "med005.step1",
        SpeechAct.ACTION,
        "Help is being arranged, and if the person can cough, speak or breathe, encourage them to keep coughing and do not put your fingers in their mouth.",
    ),
    _en(
        "med005.question_age",
        SpeechAct.QUESTION,
        "Is the person an adult, a child, or an infant?",
    ),
    _en(
        "med005.step2",
        SpeechAct.ACTION,
        "If they cannot breathe, cough or speak, stand behind them if you can and give firm blows between the shoulder blades.",
    ),
    _en(
        "med005.step3",
        SpeechAct.ACTION,
        "If that does not clear it, give abdominal thrusts if you know how and it is safe, and keep alternating until the object comes out or they become unconscious.",
    ),
    _en(
        "med005.step4",
        SpeechAct.ACTION,
        "If they become unconscious, lay them flat, and if you see the object clearly in the mouth remove it, but do not do blind finger sweeps.",
    ),
    _en(
        "med006.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so stay safe and if it is safe press firmly on the bleeding area now.",
    ),
    _en(
        "med006.question_severity",
        SpeechAct.QUESTION,
        "Is the blood spurting or soaking through cloth?",
    ),
    _en(
        "med006.step2",
        SpeechAct.ACTION,
        "Use a clean cloth or clothing, press hard, and do not keep lifting it to check; if blood soaks through, put another cloth on top and keep pressing.",
    ),
    _en(
        "med006.step3",
        SpeechAct.ACTION,
        "Keep the person still and warm, do not give food or drink, and tell me if they become sleepy, confused, or stop breathing normally.",
    ),
    _en(
        "med007.step1",
        SpeechAct.ACTION,
        "Move objects away so they cannot hit them, do not hold them down, and do not put anything in their mouth.",
    ),
    _en(
        "med007.step2",
        SpeechAct.ACTION,
        "Note the time the seizure started.",
    ),
    _en(
        "med007.step3",
        SpeechAct.ACTION,
        "When movement stops, check if they are breathing normally, let them rest on their side if safe, and stay with them.",
    ),
    _en(
        "med008.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so do not taste, smell or touch the substance and move away from fumes if it is safe.",
    ),
    _en(
        "med008.step2",
        SpeechAct.ACTION,
        "If swallowed, do not make them vomit unless a poison specialist or approved local SOP says so, and keep the container for responders if safe.",
    ),
    _en(
        "med008.step3",
        SpeechAct.ACTION,
        "If you are on the phone with the person at risk, you are not in trouble and we are sending help, so stay with me and keep them supervised if safe.",
    ),
    _en(
        "med009.step1",
        SpeechAct.ACTION,
        "If the person is on fire, get them down and roll them, or cover the flames with a heavy cloth if safe, and move away from smoke or fire.",
    ),
    _en(
        "med009.step2",
        SpeechAct.ACTION,
        "Cool the burn with clean running water if available, and do not apply oil, butter, toothpaste or creams.",
    ),
    _en(
        "med009.step3",
        SpeechAct.ACTION,
        "Do not touch an electrical victim until the power is isolated, and tell me immediately if they have breathing difficulty or become unconscious.",
    ),
    _en(
        "med010.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so keep the mother as comfortable and private as possible and prepare towels and unlock the door.",
    ),
    _en(
        "med010.step2",
        SpeechAct.ACTION,
        "If the baby is coming now, tell me and keep the mother calm, and do not pull the baby or the cord.",
    ),
    _en(
        "med010.step3",
        SpeechAct.ACTION,
        "After birth, keep the baby warm and near the mother, watch the baby's breathing, and tell me immediately about heavy bleeding or a baby not breathing.",
    ),
    _en(
        "med011.step1",
        SpeechAct.ACTION,
        "Do not enter dangerous water if you are not trained, but call out and reach or throw something floating if safe.",
    ),
    _en(
        "med011.question_severity",
        SpeechAct.QUESTION,
        "Is the person still in the water or out of the water?",
    ),
    _en(
        "med011.step2",
        SpeechAct.ACTION,
        "If the person is out of the water, check if they are awake and breathing normally, and if not, I will guide CPR.",
    ),
    _en(
        "med011.step3",
        SpeechAct.ACTION,
        "If they are breathing, keep them warm and monitor closely, and move to higher ground if there is flood or fast current.",
    ),
    _en(
        "tra002.step1",
        SpeechAct.ACTION,
        "Help is being arranged, so do not move the person unless they are in immediate danger.",
    ),
    _en(
        "tra002.step2",
        SpeechAct.ACTION,
        "Tell them to stay still, keep the head and neck as still as possible, and do not give food or drink.",
    ),
    _en(
        "tra002.step3",
        SpeechAct.ACTION,
        "If they are bleeding, press on the wound with a cloth without pressing on an obvious skull fracture, and tell me immediately if they become unconscious or stop breathing normally.",
    ),
    _en(
        "fir002.step1",
        SpeechAct.ACTION,
        "Move away from the substance and fumes now if you can do so safely, and do not touch or smell it to check.",
    ),
    _en(
        "fir002.step2",
        SpeechAct.ACTION,
        "If you suspect a gas leak, do not switch lights or electrical devices on or off and do not smoke; leave the area.",
    ),
    _en(
        "fir002.step3",
        SpeechAct.ACTION,
        "Keep others away and tell me immediately if anyone has breathing difficulty or there is fire or explosion risk.",
    ),
    _en(
        "fir003.step1",
        SpeechAct.ACTION,
        "Do not try to force the doors or climb out, and stay inside unless responders tell you otherwise.",
    ),
    _en(
        "fir003.step2",
        SpeechAct.ACTION,
        "Press the alarm or intercom if it is not already done, sit down if you feel dizzy, and stay calm.",
    ),
    _en(
        "fir003.step3",
        SpeechAct.ACTION,
        "Tell me immediately if anyone has chest pain, breathing difficulty, or faints.",
    ),
    _en(
        "pol001.step1",
        SpeechAct.ACTION,
        "You are not in trouble and help is being arranged, so if it is safe to speak tell me where you are.",
    ),
    _en(
        "pol001.step2",
        SpeechAct.ACTION,
        "If the person hurting you is nearby, answer yes or no only, and move away from weapons and the kitchen if you can do so safely.",
    ),
    _en(
        "pol001.step3",
        SpeechAct.ACTION,
        "Do not confront or negotiate with the person, and tell me immediately if you can leave to a safer place.",
    ),
    _en(
        "pol002.step1",
        SpeechAct.ACTION,
        "Get to a safe place if you can, do not confront them, and stay hidden and quiet if that is safest.",
    ),
    _en(
        "pol002.step2",
        SpeechAct.ACTION,
        "If you are witnessing from safety, stay where you are, do not follow the suspect, and tell me what you can see.",
    ),
    _en(
        "pol002.step3",
        SpeechAct.ACTION,
        "Do not chase, film closely, disarm or confront the suspect, and tell me immediately if anyone is injured.",
    ),
    _en(
        "pol003.step1",
        SpeechAct.ACTION,
        "We will gather details quickly so responders know who to look for, so keep the caregiver at the last-known location if safe.",
    ),
    _en(
        "pol003.step2",
        SpeechAct.ACTION,
        "Tell me the child's name, age and what they were wearing, and the last place and time they were seen.",
    ),
    _en(
        "pol003.step3",
        SpeechAct.ACTION,
        "Do not wait 24 hours to report, and tell me immediately if there is any suspicion of abduction or immediate danger.",
    ),
    _en(
        "res001.step1",
        SpeechAct.ACTION,
        "Do not enter an unstable area, move to safety, and keep others back.",
    ),
    _en(
        "res001.step2",
        SpeechAct.ACTION,
        "If you are trapped, stay as still as you can and protect your mouth and nose from dust with cloth if available.",
    ),
    _en(
        "res001.step3",
        SpeechAct.ACTION,
        "Tap or call out only when you hear rescuers nearby, and tell me the room, floor and side of the building where you are.",
    ),
    _en(
        "dis001.step1",
        SpeechAct.ACTION,
        "Move to higher ground if you can do so safely, and do not walk or drive through moving floodwater.",
    ),
    _en(
        "dis001.step2",
        SpeechAct.ACTION,
        "If trapped, stay where rescuers can see you if safe, keep your phone battery, and signal with light or bright cloth if available.",
    ),
    _en(
        "dis001.step3",
        SpeechAct.ACTION,
        "Move away from slopes, fallen trees, cracks and unstable ground, and do not go back to retrieve belongings.",
    ),
    _en(
        "mci001.step1",
        SpeechAct.ACTION,
        "Help is being arranged for a major incident, so do not put yourself in danger and move to a safe vantage point if possible.",
    ),
    _en(
        "mci001.step2",
        SpeechAct.ACTION,
        "Tell me roughly how many people are not moving, trapped, bleeding heavily, or walking wounded.",
    ),
    _en(
        "mci001.step3",
        SpeechAct.ACTION,
        "Tell people who can walk to move to a safe area away from smoke, fuel, unstable structures or traffic, and stay there.",
    ),
    _en(
        "mh001.step1",
        SpeechAct.ACTION,
        "I am glad you called and I will stay with you while help is arranged, so move away from the edge, weapon or medicine if you can and put some distance between you and it.",
    ),
    _en(
        "mh001.step2",
        SpeechAct.ACTION,
        "You do not have to solve everything right now, just stay with me for the next minute, and speak calmly if you are with the person.",
    ),
    _en(
        "mh001.step3",
        SpeechAct.ACTION,
        "Do not argue, threaten, shame or crowd them, and tell me immediately if they have taken anything or injured themselves.",
    ),
)

CRITICAL_TEMPLATES: Mapping[tuple[str, Language], CriticalTemplate] = MappingProxyType(
    {(item.template_id, item.language): item for item in _TEMPLATE_LIST}
)


def get_template(template_id: str, language: Language) -> CriticalTemplate:
    try:
        return CRITICAL_TEMPLATES[(template_id, language)]
    except KeyError as exc:
        raise KeyError(f"Unknown critical template: {template_id}/{language.value}") from exc
