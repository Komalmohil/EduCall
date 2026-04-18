"""Tests for conversation state machine."""

import pytest
from app.core.state_machine import (
    ConversationStateMachine,
    ConversationState,
    determine_trigger,
)


def test_initial_state():
    """Test initial state is GREETING."""
    sm = ConversationStateMachine()
    assert sm.current_state == ConversationState.GREETING


def test_custom_initial_state():
    """Test custom initial state."""
    sm = ConversationStateMachine(initial_state=ConversationState.ANSWERING)
    assert sm.current_state == ConversationState.ANSWERING


def test_valid_transition():
    """Test valid state transition."""
    sm = ConversationStateMachine()
    
    new_state = sm.transition("user_question")
    assert new_state == ConversationState.ANSWERING
    assert sm.current_state == ConversationState.ANSWERING


def test_invalid_transition():
    """Test invalid state transition."""
    sm = ConversationStateMachine()
    
    new_state = sm.transition("invalid_trigger")
    assert new_state is None
    assert sm.current_state == ConversationState.GREETING


def test_can_transition():
    """Test can_transition check."""
    sm = ConversationStateMachine()
    
    assert sm.can_transition("user_question") is True
    assert sm.can_transition("invalid_trigger") is False


def test_available_triggers():
    """Test getting available triggers."""
    sm = ConversationStateMachine()
    
    triggers = sm.get_available_triggers()
    assert "user_question" in triggers
    assert "start_qualification" in triggers


def test_state_history():
    """Test state history tracking."""
    sm = ConversationStateMachine()
    
    sm.transition("user_question")
    sm.transition("trigger_qualify")
    
    assert len(sm.state_history) == 3
    assert sm.state_history[0] == ConversationState.GREETING
    assert sm.state_history[1] == ConversationState.ANSWERING
    assert sm.state_history[2] == ConversationState.QUALIFYING


def test_terminal_state():
    """Test terminal state detection."""
    sm = ConversationStateMachine(initial_state=ConversationState.ENDED)
    assert sm.is_terminal() is True
    
    sm2 = ConversationStateMachine()
    assert sm2.is_terminal() is False


def test_reset():
    """Test state machine reset."""
    sm = ConversationStateMachine()
    sm.transition("user_question")
    
    sm.reset()
    assert sm.current_state == ConversationState.GREETING
    assert len(sm.state_history) == 1


def test_escalation_complete_returns_to_answering():
    """After human is queued, FSM can move back to ANSWERING for KB while user waits."""
    sm = ConversationStateMachine(initial_state=ConversationState.ESCALATING)
    ns = sm.transition("escalation_complete")
    assert ns == ConversationState.ANSWERING
    assert sm.current_state == ConversationState.ANSWERING


def test_determine_trigger_escalation():
    """Test trigger determination for escalation."""
    trigger = determine_trigger(
        "I want to speak to a human please",
        ConversationState.ANSWERING,
    )
    assert trigger == "request_human"


def test_determine_trigger_question():
    """Test trigger determination for questions."""
    trigger = determine_trigger(
        "What services do you offer?",
        ConversationState.GREETING,
    )
    assert trigger == "user_question"


def test_determine_trigger_qualify():
    """Test trigger determination for qualification."""
    trigger = determine_trigger(
        "We need a web application",
        ConversationState.ANSWERING,
    )
    assert trigger == "trigger_qualify"


def test_determine_trigger_booking():
    """Test trigger determination for booking."""
    trigger = determine_trigger(
        "Yes, that time works for me. Please book it.",
        ConversationState.BOOKING,
    )
    assert trigger == "slot_selected"


def test_determine_trigger_confirm_escalation():
    trigger = determine_trigger("yes please", ConversationState.ESCALATING)
    assert trigger == "confirm_escalation"


def test_determine_trigger_decline_escalation():
    trigger = determine_trigger("no thanks", ConversationState.ESCALATING)
    assert trigger == "decline_escalation"


def test_confirm_escalation_leaves_escalating_state():
    sm = ConversationStateMachine(initial_state=ConversationState.ESCALATING)
    ns = sm.transition("confirm_escalation")
    assert ns == ConversationState.ANSWERING
    assert sm.current_state == ConversationState.ANSWERING


def test_determine_trigger_repeat_human_while_escalating():
    """Re-stating human intent while waiting for Yes should confirm, not fall through to request_human (invalid)."""
    trigger = determine_trigger(
        "I need to speak to a human",
        ConversationState.ESCALATING,
    )
    assert trigger == "confirm_escalation"
