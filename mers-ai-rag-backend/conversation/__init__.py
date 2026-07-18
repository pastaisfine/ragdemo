"""Typed foundations for the Main Voice Agent conversation layer."""

from conversation.intake import advance_intake
from conversation.intake_extraction import (
    DeterministicIntakeExtractionService,
    GeminiIntakeExtractionService,
    IntakeExtraction,
    IntakeExtractionService,
    IntakeExtractionSource,
)
from conversation.models import (
    GeneratedSpeech,
    IntakeField,
    IntakeState,
    IntakeStatus,
    Language,
    SpeechAct,
)
from conversation.orchestrator import (
    ConversationOrchestrator,
    ConversationRuntimeError,
    DuplicateFinalConflict,
    InvalidConversationState,
)
from conversation.registry import (
    ConversationCapacityError,
    ConversationNotFoundError,
    ConversationRegistry,
)
from conversation.retrieval import (
    HybridRetrievalService,
    RetrievalResult,
    RetrievalService,
)
from conversation.runtime_models import (
    ConversationSnapshot,
    End,
    Listen,
    OutboundCommand,
    RetrievalState,
    RuntimeState,
    Speak,
)
from conversation.wording import DeterministicWordingService, WordingService

ARCHITECTURE_LABEL = "Main Voice Agent"
PLANNED_IMPLEMENTATION = "ConversationOrchestrator"

__all__ = [
    "ARCHITECTURE_LABEL",
    "PLANNED_IMPLEMENTATION",
    "GeneratedSpeech",
    "ConversationCapacityError",
    "ConversationNotFoundError",
    "ConversationOrchestrator",
    "ConversationRegistry",
    "ConversationRuntimeError",
    "ConversationSnapshot",
    "DeterministicIntakeExtractionService",
    "DeterministicWordingService",
    "DuplicateFinalConflict",
    "End",
    "HybridRetrievalService",
    "GeminiIntakeExtractionService",
    "IntakeExtraction",
    "IntakeExtractionService",
    "IntakeExtractionSource",
    "IntakeField",
    "IntakeState",
    "IntakeStatus",
    "Language",
    "Listen",
    "InvalidConversationState",
    "OutboundCommand",
    "RetrievalResult",
    "RetrievalService",
    "RetrievalState",
    "RuntimeState",
    "Speak",
    "SpeechAct",
    "WordingService",
    "advance_intake",
]
