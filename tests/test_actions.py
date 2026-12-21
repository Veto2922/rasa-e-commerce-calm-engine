"""Unit tests for CALM custom actions with mocked BackendClient and LLM."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from rasa_sdk import Tracker
from rasa_sdk.executor import CollectingDispatcher

# Put `rasa/` on sys.path so `actions` resolves to the local action package
# rather than colliding with the installed `rasa` library namespace.
_RASA_DIR = str(Path(__file__).resolve().parent.parent / "rasa")
if _RASA_DIR not in sys.path:
    sys.path.insert(0, _RASA_DIR)

from actions.action_human_handoff import ActionHumanHandoff
from actions.backend_client import (
    BackendAPIError,
    BackendUnavailableError,
)
from actions.order_actions import (
    ActionCreateOrder,
    ValidateCustomerName,
    ValidateShoeModel,
    ValidateShoeSize,
)
from actions.return_actions import (
    ActionCreateReturn,
    ValidateOrderCode,
    ValidateReturnReason,
)

SAMPLE_CATALOG = [
    {
        "id": 1,
        "name": "Air Runner Pro",
        "size": 42.0,
        "price": 120.0,
        "stock_quantity": 5,
    },
    {
        "id": 2,
        "name": "Air Runner Pro",
        "size": 43.0,
        "price": 120.0,
        "stock_quantity": 0,
    },
    {
        "id": 3,
        "name": "Classic Street",
        "size": 40.0,
        "price": 95.0,
        "stock_quantity": 8,
    },
]


def _make_tracker(
    slots: dict | None = None,
    events: list[dict] | None = None,
) -> Tracker:
    """Create a minimal Rasa SDK Tracker for unit testing actions."""
    return Tracker(
        sender_id="test-user",
        slots=slots or {},
        latest_message={"text": ""},
        events=events or [],
        paused=False,
        followup_action=None,
        active_loop={},
        latest_action_name=None,
    )


def _slots_dict(events: list[dict]) -> dict:
    """Convert returned SlotSet events into a plain name->value mapping."""
    return {e["name"]: e["value"] for e in events if e.get("event") == "slot"}


async def test_validate_shoe_model_canonical_and_unknown() -> None:
    """ValidateShoeModel canonicalizes valid names and rejects unknown models."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    action = ValidateShoeModel(backend_client=client)
    dispatcher = CollectingDispatcher()

    valid_events = await action.run(
        dispatcher,
        _make_tracker({"shoe_model": "air runner pro"}),
        {},
    )
    assert _slots_dict(valid_events)["shoe_model"] == "Air Runner Pro"
    assert _slots_dict(valid_events)["backend_unavailable"] is False

    bad_events = await action.run(
        dispatcher,
        _make_tracker({"shoe_model": "Moon Boots"}),
        {},
    )
    assert _slots_dict(bad_events)["shoe_model"] is None
    assert "Air Runner Pro" in _slots_dict(bad_events)["available_models"]
    assert dispatcher.messages[-1]["template"] == "utter_invalid_shoe_model"


async def test_validate_shoe_model_checks_inline_size() -> None:
    """ValidateShoeModel populates SKU details when size is supplied inline."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    action = ValidateShoeModel(backend_client=client)
    dispatcher = CollectingDispatcher()

    ok_events = await action.run(
        dispatcher,
        _make_tracker({"shoe_model": "Air Runner Pro", "shoe_size": "42"}),
        {},
    )
    ok_slots = _slots_dict(ok_events)
    assert ok_slots["matched_shoe_id"] == 1
    assert ok_slots["matched_shoe_price"] == 120.0

    oos_events = await action.run(
        dispatcher,
        _make_tracker({"shoe_model": "Air Runner Pro", "shoe_size": "43"}),
        {},
    )
    oos_slots = _slots_dict(oos_events)
    assert oos_slots["shoe_size"] is None
    assert "42" in oos_slots["available_sizes"]
    assert dispatcher.messages[-1]["template"] == "utter_shoe_out_of_stock"


async def test_validate_shoe_model_backend_unavailable() -> None:
    """ValidateShoeModel sets sentinel and backend_unavailable on transport error."""
    client = MagicMock()
    client.list_shoes = AsyncMock(side_effect=BackendUnavailableError("down"))
    action = ValidateShoeModel(backend_client=client)

    events = await action.run(
        CollectingDispatcher(),
        _make_tracker({"shoe_model": "Air Runner Pro"}),
        {},
    )
    slots = _slots_dict(events)
    assert slots["shoe_model"] == "__error__"
    assert slots["backend_unavailable"] is True


async def test_validate_shoe_size_valid_invalid_and_oos() -> None:
    """ValidateShoeSize handles valid stock, invalid format, and out-of-stock SKUs."""
    client = MagicMock()
    client.list_shoes = AsyncMock(return_value=SAMPLE_CATALOG)
    action = ValidateShoeSize(backend_client=client)
    dispatcher = CollectingDispatcher()

    ok_slots = _slots_dict(
        await action.run(
            dispatcher,
            _make_tracker({"shoe_model": "Air Runner Pro", "shoe_size": "size 42"}),
            {},
        )
    )
    assert ok_slots["shoe_size"] == "42"
    assert ok_slots["matched_shoe_id"] == 1
    assert ok_slots["matched_shoe_price"] == 120.0

    bad_slots = _slots_dict(
        await action.run(
            dispatcher,
            _make_tracker({"shoe_model": "Air Runner Pro", "shoe_size": "huge"}),
            {},
        )
    )
    assert bad_slots["shoe_size"] is None
    assert dispatcher.messages[-1]["template"] == "utter_invalid_shoe_size"

    oos_slots = _slots_dict(
        await action.run(
            dispatcher,
            _make_tracker({"shoe_model": "Air Runner Pro", "shoe_size": "43"}),
            {},
        )
    )
    assert oos_slots["shoe_size"] is None
    assert dispatcher.messages[-1]["template"] == "utter_shoe_out_of_stock"


async def test_validate_customer_name() -> None:
    """ValidateCustomerName accepts valid names and rejects blank/numeric text."""
    action = ValidateCustomerName()
    dispatcher = CollectingDispatcher()

    ok_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"customer_name": " Alice Smith "}), {})
    )
    assert ok_slots["customer_name"] == "Alice Smith"

    bad_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"customer_name": "12345"}), {})
    )
    assert bad_slots["customer_name"] is None
    assert dispatcher.messages[-1]["template"] == "utter_invalid_customer_name"


async def test_action_create_order_success_and_errors() -> None:
    """ActionCreateOrder handles 201 creation, OUT_OF_STOCK, and backend outage."""
    client = MagicMock()
    client.create_order = AsyncMock(return_value={"order_code": "ORD-1004"})
    action = ActionCreateOrder(backend_client=client)
    tracker = _make_tracker(
        {
            "shoe_model": "Air Runner Pro",
            "shoe_size": "42",
            "customer_name": "Alice Smith",
        }
    )

    ok_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert ok_slots["last_order_code"] == "ORD-1004"
    assert ok_slots["action_error_code"] is None
    assert ok_slots["backend_unavailable"] is False

    client.create_order = AsyncMock(
        side_effect=BackendAPIError(
            "Out of stock.", status_code=409, error_code="OUT_OF_STOCK"
        )
    )
    oos_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert oos_slots["action_error_code"] == "OUT_OF_STOCK"

    client.create_order = AsyncMock(side_effect=BackendUnavailableError("timeout"))
    down_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert down_slots["backend_unavailable"] is True


async def test_validate_order_code_paths() -> None:
    """ValidateOrderCode checks format, 404, ineligible, eligible, and outage."""
    client = MagicMock()
    action = ValidateOrderCode(backend_client=client)
    dispatcher = CollectingDispatcher()

    bad_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"order_code": "12345"}), {})
    )
    assert bad_slots["order_code"] is None
    assert dispatcher.messages[-1]["template"] == "utter_invalid_order_code_format"

    client.get_order = AsyncMock(
        side_effect=BackendAPIError(
            "Not found", status_code=404, error_code="ORDER_NOT_FOUND"
        )
    )
    missing_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"order_code": "ORD-9999"}), {})
    )
    assert missing_slots["order_code"] is None
    assert dispatcher.messages[-1]["template"] == "utter_order_not_found"

    client.get_order = AsyncMock(
        return_value={
            "order_code": "ORD-1003",
            "eligible_for_return": False,
            "ineligibility_reason": "Order status is 'returned'.",
        }
    )
    ineligible_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"order_code": "ord-1003"}), {})
    )
    assert ineligible_slots["order_code"] == "ORD-1003"
    assert ineligible_slots["is_order_eligible"] is False
    assert "returned" in ineligible_slots["ineligibility_reason"]

    client.get_order = AsyncMock(
        return_value={
            "order_code": "ORD-1001",
            "eligible_for_return": True,
            "ineligibility_reason": None,
        }
    )
    eligible_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"order_code": "ord-1001"}), {})
    )
    assert eligible_slots["order_code"] == "ORD-1001"
    assert eligible_slots["is_order_eligible"] is True

    client.get_order = AsyncMock(side_effect=BackendUnavailableError("offline"))
    down_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"order_code": "ORD-1001"}), {})
    )
    assert down_slots["order_code"] == "__error__"
    assert down_slots["backend_unavailable"] is True


async def test_validate_return_reason() -> None:
    """ValidateReturnReason enforces 3-300 trimmed characters."""
    action = ValidateReturnReason()
    dispatcher = CollectingDispatcher()

    ok_slots = _slots_dict(
        await action.run(
            dispatcher, _make_tracker({"return_reason": "  Too small  "}), {}
        )
    )
    assert ok_slots["return_reason"] == "Too small"

    bad_slots = _slots_dict(
        await action.run(dispatcher, _make_tracker({"return_reason": "no"}), {})
    )
    assert bad_slots["return_reason"] is None
    assert dispatcher.messages[-1]["template"] == "utter_invalid_return_reason"


async def test_action_create_return_success_and_errors() -> None:
    """ActionCreateReturn handles success, duplicate conflict, and outage."""
    client = MagicMock()
    client.create_return = AsyncMock(return_value={"return_code": "RET-2001"})
    action = ActionCreateReturn(backend_client=client)
    tracker = _make_tracker(
        {"order_code": "ORD-1001", "return_reason": "The size is too small"}
    )

    ok_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert ok_slots["last_return_code"] == "RET-2001"
    assert ok_slots["action_error_code"] is None

    client.create_return = AsyncMock(
        side_effect=BackendAPIError(
            "Duplicate return.", status_code=409, error_code="DUPLICATE_RETURN"
        )
    )
    dup_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert dup_slots["action_error_code"] == "DUPLICATE_RETURN"
    assert dup_slots["ineligibility_reason"] == "Duplicate return."

    client.create_return = AsyncMock(side_effect=BackendUnavailableError("timeout"))
    down_slots = _slots_dict(await action.run(CollectingDispatcher(), tracker, {}))
    assert down_slots["backend_unavailable"] is True


async def test_action_human_handoff_success_and_fallback() -> None:
    """ActionHumanHandoff summarizes transcript and falls back gracefully on error."""
    action = ActionHumanHandoff()
    tracker = _make_tracker(
        events=[
            {"event": "user", "text": "Need help with ORD-1001"},
            {"event": "bot", "text": "Connecting you to support."},
        ]
    )
    dispatcher = CollectingDispatcher()

    fake_response = MagicMock()
    fake_response.choices = [MagicMock(message=MagicMock(content="Summary text"))]
    with patch(
        "actions.action_human_handoff.litellm.acompletion",
        new=AsyncMock(return_value=fake_response),
    ):
        await action.run(dispatcher, tracker, {})

    assert dispatcher.messages[-1]["template"] == "utter_transfer_to_manager"
    assert dispatcher.messages[-1]["summary"] == "Summary text"

    with patch(
        "actions.action_human_handoff.litellm.acompletion",
        new=AsyncMock(side_effect=RuntimeError("LLM offline")),
    ):
        await action.run(dispatcher, tracker, {})

    assert "ORD-1001" in dispatcher.messages[-1]["summary"]
