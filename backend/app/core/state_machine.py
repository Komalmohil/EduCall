"""Conversation state machine for managing dialog flow."""

from enum import Enum
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field


class ConversationState(str, Enum):
    """Possible conversation states."""
    GREETING = "greeting"
    ANSWERING = "answering"
    QUALIFYING = "qualifying"
    BOOKING = "booking"
    CONFIRMED = "confirmed"
    ESCALATING = "escalating"
    LISTENING = "listening"
    ENDED = "ended"


@dataclass
class Transition:
    """State transition definition."""
    from_state: ConversationState
    to_state: ConversationState
    trigger: str
    conditions: Optional[List[Callable]] = None
    actions: Optional[List[Callable]] = None


class ConversationStateMachine:
    """
    State machine for managing conversation flow.

    States:
    - GREETING: Initial state, AI introduces itself
    - ANSWERING: AI answering user questions from knowledge base
    - QUALIFYING: AI asking qualification questions
    - BOOKING: AI helping schedule a meeting
    - CONFIRMED: Meeting booked, conversation wrapping up
    - ESCALATING: Transferring to human
    - LISTENING: AI in silent mode during human conversation
    - ENDED: Conversation complete

    Transitions are triggered by:
    - User actions (asking questions, providing info)
    - AI decisions (qualification complete, need escalation)
    - External events (human joined, call ended)
    """

    TRANSITIONS = [
        # From GREETING
        Transition(ConversationState.GREETING, ConversationState.ANSWERING, "user_question"),
        Transition(ConversationState.GREETING, ConversationState.QUALIFYING, "start_qualification"),
        Transition(ConversationState.GREETING, ConversationState.BOOKING, "want_to_book"),
        Transition(ConversationState.GREETING, ConversationState.ENDED, "user_leaves"),
        Transition(ConversationState.GREETING, ConversationState.ESCALATING, "request_human"),

        # From ANSWERING
        Transition(ConversationState.ANSWERING, ConversationState.ANSWERING, "more_questions"),
        Transition(ConversationState.ANSWERING, ConversationState.QUALIFYING, "trigger_qualify"),
        Transition(ConversationState.ANSWERING, ConversationState.BOOKING, "want_to_book"),
        Transition(ConversationState.ANSWERING, ConversationState.ESCALATING, "request_human"),
        Transition(ConversationState.ANSWERING, ConversationState.ESCALATING, "confirm_escalation"),
        Transition(ConversationState.ANSWERING, ConversationState.ENDED, "user_leaves"),

        # From QUALIFYING
        Transition(ConversationState.QUALIFYING, ConversationState.QUALIFYING, "next_question"),
        Transition(ConversationState.QUALIFYING, ConversationState.BOOKING, "qualified"),
        Transition(ConversationState.QUALIFYING, ConversationState.BOOKING, "want_to_book"),
        Transition(ConversationState.QUALIFYING, ConversationState.ANSWERING, "user_question"),
        Transition(ConversationState.QUALIFYING, ConversationState.ESCALATING, "low_confidence"),
        Transition(ConversationState.QUALIFYING, ConversationState.ESCALATING, "request_human"),
        Transition(ConversationState.QUALIFYING, ConversationState.ESCALATING, "confirm_escalation"),
        Transition(ConversationState.QUALIFYING, ConversationState.ENDED, "user_leaves"),

        # From BOOKING
        Transition(ConversationState.BOOKING, ConversationState.BOOKING, "want_to_book"),  # repeat intent; stay in flow
        Transition(ConversationState.BOOKING, ConversationState.BOOKING, "confirm_booking"),
        Transition(ConversationState.BOOKING, ConversationState.ANSWERING, "decline_booking"),
        Transition(ConversationState.BOOKING, ConversationState.CONFIRMED, "slot_selected"),
        Transition(ConversationState.BOOKING, ConversationState.ESCALATING, "user_requests_human"),
        Transition(ConversationState.BOOKING, ConversationState.ESCALATING, "confirm_escalation"),
        Transition(ConversationState.BOOKING, ConversationState.ANSWERING, "user_question"),
        Transition(ConversationState.BOOKING, ConversationState.ENDED, "user_leaves"),

        # From ESCALATING (confirm leaves this state — self-loop caused confirmation / LLM loops)
        Transition(ConversationState.ESCALATING, ConversationState.ANSWERING, "confirm_escalation"),
        Transition(ConversationState.ESCALATING, ConversationState.ANSWERING, "decline_escalation"),
        Transition(ConversationState.ESCALATING, ConversationState.ESCALATING, "user_question"),
        Transition(ConversationState.ESCALATING, ConversationState.ANSWERING, "escalation_complete"),
        Transition(ConversationState.ESCALATING, ConversationState.LISTENING, "human_joined"),
        Transition(ConversationState.ESCALATING, ConversationState.ANSWERING, "escalation_failed"),
        Transition(ConversationState.ESCALATING, ConversationState.ENDED, "user_leaves"),

        # From LISTENING
        Transition(ConversationState.LISTENING, ConversationState.ENDED, "call_ended"),

        # From CONFIRMED
        Transition(ConversationState.CONFIRMED, ConversationState.ENDED, "conversation_complete"),
        Transition(ConversationState.CONFIRMED, ConversationState.ANSWERING, "user_question"),
    ]

    def __init__(self, initial_state: ConversationState = ConversationState.GREETING):
        self.current_state = initial_state
        self.state_history: List[ConversationState] = [initial_state]
        self.transition_map = self._build_transition_map()

    def _build_transition_map(self) -> Dict[str, Dict[str, ConversationState]]:
        """Build a lookup map for transitions."""
        transition_map = {}
        for t in self.TRANSITIONS:
            if t.from_state.value not in transition_map:
                transition_map[t.from_state.value] = {}
            transition_map[t.from_state.value][t.trigger] = t.to_state
        return transition_map

    def can_transition(self, trigger: str) -> bool:
        """Check if a transition is possible with the given trigger."""
        current = self.current_state.value
        return (
            current in self.transition_map and
            trigger in self.transition_map[current]
        )

    def transition(self, trigger: str) -> Optional[ConversationState]:
        """
        Attempt a state transition.

        Args:
            trigger: The trigger event name

        Returns:
            New state if transition successful, None otherwise
        """
        if not self.can_transition(trigger):
            return None

        new_state = self.transition_map[self.current_state.value][trigger]
        self.current_state = new_state
        self.state_history.append(new_state)

        return new_state

    def get_available_triggers(self) -> List[str]:
        """Get list of available triggers from current state."""
        current = self.current_state.value
        if current in self.transition_map:
            return list(self.transition_map[current].keys())
        return []

    def is_terminal(self) -> bool:
        """Check if current state is terminal."""
        return self.current_state == ConversationState.ENDED

    def reset(self, initial_state: ConversationState = ConversationState.GREETING):
        """Reset the state machine."""
        self.current_state = initial_state
        self.state_history = [initial_state]


def is_escalation_affirmative_reply(user_message: str) -> bool:
    """Short replies that confirm human transfer after the bot asked for Yes (ESCALATING + orchestrator)."""
    message_lower = user_message.lower()
    ml_stripped = message_lower.strip().rstrip(".!?")
    confirm_exact = (
        "yes",
        "yeah",
        "yep",
        "sure",
        "please",
        "ok",
        "okay",
        "confirm",
        "go ahead",
        "absolutely",
    )
    if ml_stripped in confirm_exact:
        return True
    for p in ("yes", "yeah", "yep", "sure", "ok", "okay"):
        if (
            ml_stripped.startswith(p + " ")
            or ml_stripped.startswith(p + ",")
        ) and len(ml_stripped) < 40:
            return True
    return False


def determine_trigger(
    user_message: str,
    current_state: ConversationState,
    qualification_complete: bool = False,
    confidence: float = 1.0,
) -> str:
    """
    Determine the appropriate trigger based on user message and context.

    This is a simple rule-based approach. In production, this could use
    ML classification or more sophisticated NLU.
    """
    message_lower = user_message.lower()
    ml_stripped = message_lower.strip().rstrip(".!?")

    escalation_keywords = [
        "speak to human", "talk to someone", "real person",
        "speak to a person", "human agent", "customer service", "get a person",
        "speak to manager", "talk to manager", "representative", "get a human",
        "get human", "need human", "need a human", "want human", "want a human",
        "talk to human", "talk to a human", "human please", "live agent", "live person",
        "huamn", "humin",  # common typos for "human"
        "connect to human", "connect me to human", "connect me with a human", "connect to a person",
        "transfer to human", "i want to talk to a human", "i want to speak to a human",
        "connect to a human", "transfer to a person", "connect me to a person",
    ]

    # Waiting for Yes/No after offering human transfer — before generic keyword checks
    if current_state == ConversationState.ESCALATING:
        decline_escalation = (
            "no",
            "nope",
            "cancel",
            "never mind",
            "nevermind",
            "nah",
            "not really",
            "no thanks",
            "no thank you",
        )
        if ml_stripped in decline_escalation:
            return "decline_escalation"
        if ml_stripped.startswith("no ") or ml_stripped.startswith("no,"):
            return "decline_escalation"
        if is_escalation_affirmative_reply(user_message):
            return "confirm_escalation"
        # Repeated "I want a human" while already in this flow — treat as confirm (dup queue handled upstream)
        if any(kw in message_lower for kw in escalation_keywords):
            return "confirm_escalation"
        return "user_question"

    if any(kw in message_lower for kw in escalation_keywords):
        return "request_human"

    # Check for booking/scheduling intent (voice and chat: e.g. "I want to make a booking")
    booking_keywords = [
        "book", "booking", "schedule", "scheduling", "appointment", "set up a meeting",
        "want to book", "want to schedule", "like to schedule", "like to book",
        "schedule a call", "book a call", "schedule a meeting", "book a meeting",
        "set up a call", "make an appointment", "book a slot", "schedule a slot",
        "make a booking", "make booking", "can you book", "can you schedule",
        "i want to make a booking", "i want to book", "i would like to book",
        "i would like to schedule", "want to make a booking",
    ]
    if any(kw in message_lower for kw in booking_keywords):
        if current_state in (
            ConversationState.GREETING,
            ConversationState.ANSWERING,
            ConversationState.QUALIFYING,
            ConversationState.BOOKING,
        ):
            return "want_to_book"

    # Check for goodbye/end
    end_keywords = ["bye", "goodbye", "thanks", "thank you", "that's all", "no more"]
    if any(kw in message_lower for kw in end_keywords):
        if current_state == ConversationState.CONFIRMED:
            return "conversation_complete"
        # Don't end if just saying thanks in middle of conversation
        if len(message_lower) < 20:  # Short message
            return "user_leaves"

    # Check for questions (question marks, question words)
    question_indicators = ["?", "what", "how", "why", "when", "where", "who", "can you", "do you", "is there"]
    is_question = any(q in message_lower for q in question_indicators)

    # State-specific logic
    if current_state == ConversationState.GREETING:
        if is_question:
            return "user_question"
        return "start_qualification"

    elif current_state == ConversationState.ANSWERING:
        if is_question:
            return "more_questions"
        # After answering some questions, try to qualify
        return "trigger_qualify"

    elif current_state == ConversationState.QUALIFYING:
        if is_question:
            return "user_question"
        if qualification_complete:
            return "qualified"
        if confidence < 0.5:
            return "low_confidence"
        return "next_question"

    elif current_state == ConversationState.BOOKING:
        # User declining booking (no) -> go back to ANSWERING so next message can use KB
        decline_phrases = ["no", "nope", "no thanks", "not now", "maybe later", "not really", "nah", "no thank you", "don't want to", "skip"]
        if any(message_lower.strip() == p or message_lower.strip().rstrip(".") == p for p in decline_phrases):
            return "decline_booking"
        # User confirming they want to book (yes) -> stay in BOOKING and collect date/time
        confirm_phrases = ["yes", "yeah", "sure", "please", "ok", "okay", "proceed", "confirm", "yep", "yes please", "go ahead"]
        if any(p in message_lower for p in confirm_phrases) and len(message_lower) < 25:
            return "confirm_booking"
        if is_question:
            return "user_question"
        # Check for time/date mentions (actual slot selected)
        if any(word in message_lower for word in ["that works", "book it", "schedule"]):
            return "slot_selected"
        return "user_question"

    # Default
    return "user_question"
