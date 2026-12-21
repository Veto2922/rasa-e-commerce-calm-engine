"""CALM custom actions for validating and submitting return requests."""

from __future__ import annotations

import logging
import re
from typing import Any

from rasa_sdk import Action, Tracker
from rasa_sdk.events import EventType, SlotSet
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.types import DomainDict

from .backend_client import (
    BackendAPIError,
    BackendClient,
    BackendUnavailableError,
    get_default_backend_client,
)

logger = logging.getLogger(__name__)

_ORDER_CODE_SEARCH = re.compile(r"\b(ORD-\d{4,})\b", re.IGNORECASE)
_MIN_REASON_LENGTH = 3
_MAX_REASON_LENGTH = 300
_ERROR_SENTINEL = "__error__"


def _extract_order_code(raw_value: Any) -> str | None:
    """Normalize and extract an `ORD-XXXX` code from user input."""
    if raw_value is None:
        return None
    match = _ORDER_CODE_SEARCH.search(str(raw_value).strip())
    return match.group(1).upper() if match else None


class ValidateOrderCode(Action):
    """Validates `order_code` format, existence, and backend return eligibility."""

    def __init__(self, backend_client: BackendClient | None = None) -> None:
        """
        Initialize the validator with an optional injectable backend client.

        Args:
            backend_client: Optional `BackendClient` override for testing.
        """
        super().__init__()
        self._client = backend_client or get_default_backend_client()

    def name(self) -> str:
        """Return the CALM slot validation action name."""
        return "validate_order_code"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Validate order code and populate eligibility slots for flow branching."""
        order_code = _extract_order_code(tracker.get_slot("order_code"))
        if order_code is None:
            dispatcher.utter_message(response="utter_invalid_order_code_format")
            return [
                SlotSet("order_code", None),
                SlotSet("is_order_eligible", None),
                SlotSet("ineligibility_reason", None),
                SlotSet("backend_unavailable", False),
            ]

        try:
            order = await self._client.get_order(order_code)
        except BackendAPIError as exc:
            if exc.status_code == 404:
                dispatcher.utter_message(response="utter_order_not_found")
            else:
                dispatcher.utter_message(response="utter_invalid_order_code_format")
            return [
                SlotSet("order_code", None),
                SlotSet("is_order_eligible", None),
                SlotSet("ineligibility_reason", None),
                SlotSet("backend_unavailable", False),
            ]
        except BackendUnavailableError:
            return [
                SlotSet("order_code", _ERROR_SENTINEL),
                SlotSet("backend_unavailable", True),
            ]

        canonical_code = str(order.get("order_code", order_code)).upper()
        if not order.get("eligible_for_return", False):
            reason = str(
                order.get("ineligibility_reason")
                or "This order cannot be returned."
            )
            return [
                SlotSet("order_code", canonical_code),
                SlotSet("is_order_eligible", False),
                SlotSet("ineligibility_reason", reason),
                SlotSet("backend_unavailable", False),
            ]

        return [
            SlotSet("order_code", canonical_code),
            SlotSet("is_order_eligible", True),
            SlotSet("ineligibility_reason", None),
            SlotSet("backend_unavailable", False),
        ]


class ValidateReturnReason(Action):
    """Validates `return_reason` length (3 to 300 trimmed characters)."""

    def name(self) -> str:
        """Return the CALM slot validation action name."""
        return "validate_return_reason"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Accept trimmed reason strings between 3 and 300 chars or clear/re-ask."""
        cleaned = str(tracker.get_slot("return_reason") or "").strip()
        if len(cleaned) < _MIN_REASON_LENGTH or len(cleaned) > _MAX_REASON_LENGTH:
            dispatcher.utter_message(response="utter_invalid_return_reason")
            return [SlotSet("return_reason", None)]
        return [SlotSet("return_reason", cleaned)]


class ActionCreateReturn(Action):
    """Creates a confirmed return request via FastAPI and reports result via slots."""

    def __init__(self, backend_client: BackendClient | None = None) -> None:
        """
        Initialize the action with an optional injectable backend client.

        Args:
            backend_client: Optional `BackendClient` override for testing.
        """
        super().__init__()
        self._client = backend_client or get_default_backend_client()

    def name(self) -> str:
        """Return the CALM action name."""
        return "action_create_return"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Submit `POST /api/v1/returns` and return status `SlotSet` events."""
        order_code = str(tracker.get_slot("order_code") or "").strip()
        return_reason = str(tracker.get_slot("return_reason") or "").strip()

        if not order_code or not return_reason:
            return [
                SlotSet("backend_unavailable", False),
                SlotSet("action_error_code", "VALIDATION_ERROR"),
                SlotSet("action_error_message", "Return details are incomplete."),
            ]

        try:
            created = await self._client.create_return(
                order_code=order_code,
                reason=return_reason,
            )
        except BackendAPIError as exc:
            logger.warning("Return creation rejected by backend: %s", exc.message)
            events: list[EventType] = [
                SlotSet("backend_unavailable", False),
                SlotSet("action_error_code", exc.error_code or "RETURN_FAILED"),
                SlotSet("action_error_message", exc.message),
            ]
            if exc.error_code in ("ORDER_NOT_ELIGIBLE", "DUPLICATE_RETURN"):
                events.append(SlotSet("ineligibility_reason", exc.message))
            return events
        except BackendUnavailableError:
            return [
                SlotSet("backend_unavailable", True),
                SlotSet("action_error_code", None),
                SlotSet("action_error_message", None),
            ]

        return_code = str(created.get("return_code", ""))
        return [
            SlotSet("last_return_code", return_code),
            SlotSet("backend_unavailable", False),
            SlotSet("action_error_code", None),
            SlotSet("action_error_message", None),
        ]
