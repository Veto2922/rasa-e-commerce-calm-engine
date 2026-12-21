"""CALM custom actions for validating and creating shoe orders."""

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

_SIZE_PATTERN = re.compile(r"\d+(?:\.\d+)?")
_NAME_ALLOWED_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s'\-.]{1,79}$")
_MIN_SHOE_SIZE = 1.0
_MAX_SHOE_SIZE = 50.0
_ERROR_SENTINEL = "__error__"


def _format_size(size_value: float) -> str:
    """Format whole shoe sizes without trailing `.0` (e.g. `42` vs `42.5`)."""
    return str(int(size_value)) if float(size_value).is_integer() else f"{size_value:g}"


def _parse_shoe_size(raw_value: Any) -> float | None:
    """Extract and range-check a numeric shoe size from user text."""
    if raw_value is None:
        return None
    match = _SIZE_PATTERN.search(str(raw_value).strip())
    if not match:
        return None
    parsed = float(match.group(0))
    if parsed < _MIN_SHOE_SIZE or parsed > _MAX_SHOE_SIZE:
        return None
    return parsed


def _check_sku_stock(
    model_skus: list[dict[str, Any]],
    shoe_model: str,
    parsed_size: float,
) -> tuple[dict[str, Any] | None, list[float]]:
    """Find a matching in-stock SKU and collect all in-stock sizes for a model."""
    matched_sku = next(
        (
            sku
            for sku in model_skus
            if str(sku.get("name", "")).lower() == shoe_model.lower()
            and float(sku.get("size", -1)) == parsed_size
        ),
        None,
    )
    in_stock_sizes = sorted(
        float(sku["size"])
        for sku in model_skus
        if str(sku.get("name", "")).lower() == shoe_model.lower()
        and int(sku.get("stock_quantity", 0)) > 0
    )
    if matched_sku is None or int(matched_sku.get("stock_quantity", 0)) <= 0:
        return None, in_stock_sizes
    return matched_sku, in_stock_sizes


class ValidateShoeModel(Action):
    """Validates `shoe_model` against the backend catalog (and inline size if set)."""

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
        return "validate_shoe_model"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Verify `shoe_model` exists in the backend catalog."""
        raw_model = str(tracker.get_slot("shoe_model") or "").strip()
        if not raw_model:
            return [
                SlotSet("shoe_model", None),
                SlotSet("matched_shoe_id", None),
                SlotSet("matched_shoe_price", None),
                SlotSet("backend_unavailable", False),
            ]

        try:
            catalog = await self._client.list_shoes()
        except BackendUnavailableError:
            return [
                SlotSet("shoe_model", _ERROR_SENTINEL),
                SlotSet("backend_unavailable", True),
            ]

        canonical_names = sorted(
            {str(item["name"]) for item in catalog if "name" in item}
        )
        matched_name = next(
            (name for name in canonical_names if name.lower() == raw_model.lower()),
            None,
        )
        if matched_name is None:
            models_text = ", ".join(canonical_names) or "none currently available"
            dispatcher.utter_message(
                response="utter_invalid_shoe_model",
                available_models=models_text,
            )
            return [
                SlotSet("shoe_model", None),
                SlotSet("available_models", models_text),
                SlotSet("matched_shoe_id", None),
                SlotSet("matched_shoe_price", None),
                SlotSet("backend_unavailable", False),
            ]

        events: list[EventType] = [
            SlotSet("shoe_model", matched_name),
            SlotSet("backend_unavailable", False),
        ]

        # Handle single-shot extraction where shoe_size was supplied alongside model.
        inline_size = _parse_shoe_size(tracker.get_slot("shoe_size"))
        if inline_size is not None:
            matched_sku, in_stock_sizes = _check_sku_stock(
                catalog, matched_name, inline_size
            )
            if matched_sku is None:
                sizes_text = (
                    ", ".join(_format_size(s) for s in in_stock_sizes) or "none"
                )
                dispatcher.utter_message(
                    response="utter_shoe_out_of_stock",
                    shoe_model=matched_name,
                    available_sizes=sizes_text,
                )
                events.extend(
                    [
                        SlotSet("shoe_size", None),
                        SlotSet("available_sizes", sizes_text),
                        SlotSet("matched_shoe_id", None),
                        SlotSet("matched_shoe_price", None),
                    ]
                )
            else:
                events.extend(
                    [
                        SlotSet("shoe_size", _format_size(inline_size)),
                        SlotSet("matched_shoe_id", matched_sku.get("id")),
                        SlotSet(
                            "matched_shoe_price", float(matched_sku.get("price", 0.0))
                        ),
                    ]
                )
        return events


class ValidateShoeSize(Action):
    """Validates numeric `shoe_size` and verifies live SKU inventory."""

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
        return "validate_shoe_size"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Parse size format and verify `(shoe_model, shoe_size)` is in stock."""
        raw_size = tracker.get_slot("shoe_size")
        parsed_size = _parse_shoe_size(raw_size)
        if parsed_size is None:
            dispatcher.utter_message(response="utter_invalid_shoe_size")
            return [
                SlotSet("shoe_size", None),
                SlotSet("matched_shoe_id", None),
                SlotSet("matched_shoe_price", None),
                SlotSet("backend_unavailable", False),
            ]

        shoe_model = str(tracker.get_slot("shoe_model") or "").strip()
        if not shoe_model or shoe_model == _ERROR_SENTINEL:
            return [
                SlotSet("shoe_size", _format_size(parsed_size)),
                SlotSet("backend_unavailable", False),
            ]

        try:
            model_skus = await self._client.list_shoes(name=shoe_model)
        except BackendUnavailableError:
            return [
                SlotSet("shoe_size", _ERROR_SENTINEL),
                SlotSet("backend_unavailable", True),
            ]

        matched_sku, in_stock_sizes = _check_sku_stock(
            model_skus, shoe_model, parsed_size
        )
        if matched_sku is None:
            sizes_text = ", ".join(_format_size(s) for s in in_stock_sizes) or "none"
            dispatcher.utter_message(
                response="utter_shoe_out_of_stock",
                shoe_model=shoe_model,
                available_sizes=sizes_text,
            )
            return [
                SlotSet("shoe_size", None),
                SlotSet("available_sizes", sizes_text),
                SlotSet("matched_shoe_id", None),
                SlotSet("matched_shoe_price", None),
                SlotSet("backend_unavailable", False),
            ]

        return [
            SlotSet("shoe_size", _format_size(parsed_size)),
            SlotSet("matched_shoe_id", matched_sku.get("id")),
            SlotSet("matched_shoe_price", float(matched_sku.get("price", 0.0))),
            SlotSet("backend_unavailable", False),
        ]


class ValidateCustomerName(Action):
    """Validates `customer_name` length and permitted characters."""

    def name(self) -> str:
        """Return the CALM slot validation action name."""
        return "validate_customer_name"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Accept trimmed alphabetic names (2-80 chars) or clear and re-ask."""
        cleaned = str(tracker.get_slot("customer_name") or "").strip()
        if not _NAME_ALLOWED_PATTERN.match(cleaned) or not any(
            ch.isalpha() for ch in cleaned
        ):
            dispatcher.utter_message(response="utter_invalid_customer_name")
            return [SlotSet("customer_name", None)]
        return [SlotSet("customer_name", cleaned)]


class ActionCreateOrder(Action):
    """Creates a confirmed shoe order via FastAPI and reports result via slots."""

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
        return "action_create_order"

    async def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> list[EventType]:
        """Submit `POST /api/v1/orders` and return status `SlotSet` events."""
        shoe_model = str(tracker.get_slot("shoe_model") or "").strip()
        parsed_size = _parse_shoe_size(tracker.get_slot("shoe_size"))
        customer_name = str(tracker.get_slot("customer_name") or "").strip()

        if not shoe_model or parsed_size is None or not customer_name:
            return [
                SlotSet("backend_unavailable", False),
                SlotSet("action_error_code", "VALIDATION_ERROR"),
                SlotSet("action_error_message", "Order details are incomplete."),
            ]

        try:
            order = await self._client.create_order(
                shoe_model=shoe_model,
                size=parsed_size,
                customer_name=customer_name,
            )
        except BackendAPIError as exc:
            logger.warning("Order creation rejected by backend: %s", exc.message)
            return [
                SlotSet("backend_unavailable", False),
                SlotSet("action_error_code", exc.error_code or "ORDER_FAILED"),
                SlotSet("action_error_message", exc.message),
            ]
        except BackendUnavailableError:
            return [
                SlotSet("backend_unavailable", True),
                SlotSet("action_error_code", None),
                SlotSet("action_error_message", None),
            ]

        order_code = str(order.get("order_code", ""))
        return [
            SlotSet("last_order_code", order_code),
            SlotSet("backend_unavailable", False),
            SlotSet("action_error_code", None),
            SlotSet("action_error_message", None),
        ]
