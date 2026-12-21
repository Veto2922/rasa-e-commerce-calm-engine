from typing import Any, Dict, List, Text

import litellm
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.types import DomainDict


class ActionHumanHandoff(Action):
    """Custom action that summarizes the conversation for human handoff."""

    def name(self) -> Text:
        """Return the action name."""
        return "action_human_handoff"

    async def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: DomainDict
    ) -> List[Dict[Text, Any]]:
        """Summarize conversation history using Gemini and utter handoff message."""
        convo: List[str] = []
        for event in tracker.events:
            if event.get("event") == "user":
                user_text = str(event.get("text") or "")
                convo.append(f"user - {user_text}")
            elif event.get("event") == "bot":
                bot_text = str(event.get("text") or "")
                convo.append(f"bot - {bot_text}")
        prompt = (
            f"The following is a conversation between a bot and a human user. "
            f"Please summarise so that a human agent can easily understand the "
            f"important context. Conversation: "
            f"{convo}"
        )
        response = await litellm.acompletion(
            model="gemini/gemini-3.6-flash",
            messages=[{"role": "user", "content": prompt}],
        )
        summarised_conversation = (
            response.choices[0].message.content or "No summary available"
        )
        dispatcher.utter_message(
            response="utter_transfer_to_manager", summary=summarised_conversation
        )
        return []
