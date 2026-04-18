"""Resolve bot prompt content from BotPrompt table with fallback to defaults."""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bot import BotPrompt, PromptType, BotPersonality, DEFAULT_PROMPTS

# Defaults used when a bot has no custom prompt (e.g. no bot_id or prompt not set)
_DEFAULTS = DEFAULT_PROMPTS.get(
    BotPersonality.CUSTOMER_SUPPORT,
    DEFAULT_PROMPTS[BotPersonality.BASE_AI],
)
DEFAULT_GREETING = _DEFAULTS.get(
    PromptType.GREETING,
    "Hello! How can I help you today?",
)
DEFAULT_FALLBACK = _DEFAULTS.get(
    PromptType.FALLBACK,
    "Sorry, I don't have information regarding this. How can I help you further?",
)
DEFAULT_ESCALATION = _DEFAULTS.get(
    PromptType.ESCALATION,
    "I'm connecting you with a team member who can help further.",
)


async def get_bot_prompt_content(
    db: AsyncSession,
    bot_id: Optional[str],
    prompt_type: PromptType,
) -> str:
    """
    Return the bot's prompt content for the given type, or the default if no bot or no prompt.
    """
    if not bot_id or not bot_id.strip():
        return _default_for_type(prompt_type)
    result = await db.execute(
        select(BotPrompt.content).where(
            BotPrompt.bot_id == bot_id,
            BotPrompt.prompt_type == prompt_type,
            BotPrompt.is_active.is_(True),
        ).limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return _default_for_type(prompt_type)
    # scalar_one_or_none() with a single column returns the value directly (str); do not use row[0] or we get only the first character
    content = row if isinstance(row, str) else (row[0] if hasattr(row, "__getitem__") else row) or ""
    return (content if isinstance(content, str) else str(content)).strip() or _default_for_type(prompt_type)


def _default_for_type(prompt_type: PromptType) -> str:
    if prompt_type == PromptType.GREETING:
        return DEFAULT_GREETING
    if prompt_type == PromptType.FALLBACK:
        return DEFAULT_FALLBACK
    if prompt_type == PromptType.ESCALATION:
        return DEFAULT_ESCALATION
    if prompt_type == PromptType.SYSTEM:
        return "You are a helpful assistant."
    return DEFAULT_FALLBACK
