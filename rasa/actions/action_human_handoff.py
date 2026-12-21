"""Custom action summarizing shoe-store support conversations for handoff."""

from __future__ import annotations

import logging
from typing import Any

import litellm
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.types import DomainDict

logger = logging.getLogger(__name__)


def _build_transcript(tracker: Tracker) -> list[str]:
    """Extract ordered user/bot transcript lines from the Rasa tracker."""
    transcript: list[str] = []
    for event in tracker.events:
        event_type = event.get("event")
        text = str(event.get("text") or "").strip()
        if event_type == "user" and text:
            transcript.append(f"user - {text}")
        elif event_type == "bot" and text:
            transcript.append(f"bot - {text}")
    return transcript


class ActionHumanHandoff(Action):
    """Summarizes the conversation and hands off to a shoe-store support agent."""

    def name(self) -> str:
        """Return the CALM action name."""
        return "action_human_handoff"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[dict[str, Any]]:
        """Summarize conversation history using Gemini with a safe fallback."""
        convo = _build_transcript(tracker)
        prompt = (
            "You are assisting a shoe e-commerce support team. Summarize the "
            "following customer conversation concisely, preserving any shoe "
            "models, sizes, order codes (ORD-XXXX), return codes (RET-XXXX), "
            f"and the customer's issue. Conversation: {convo}"
        )

        try:
            response = await litellm.acompletion(
                model="gemini/gemini-3.6-flash",
                messages=[{"role": "user", "content": prompt}],
            )
            summarised_conversation = (
                response.choices[0].message.content or "No summary available."
            )
        except Exception as exc:  # noqa: BLE001 - handoff must not crash on LLM outage
            logger.warning("Human handoff summarization failed: %s", exc)
            summarised_conversation = (
                " | ".join(convo[-6:])
                if convo
                else "Customer requested live support assistance."
            )

        dispatcher.utter_message(
            response="utter_transfer_to_manager",
            summary=summarised_conversation,
        )
        return []
