"""Unit tests for OrderService, ReturnService, and ChatService."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from src.core.exceptions import (
    ChatServiceUnavailableError,
    DuplicateReturnRequestError,
    OrderNotEligibleForReturnError,
    OrderNotFoundError,
    OutOfStockError,
    ReturnNotFoundError,
    ShoeNotFoundError,
)
from src.database.models import Order, ReturnRequest, Shoe
from src.schemas import ChatRequest, OrderCreateRequest, ReturnCreateRequest
from src.services import ChatService, OrderService, ReturnService


async def test_order_service_list_shoes(mock_db: MagicMock, sample_shoe: Shoe) -> None:
    """list_shoes returns wrapped ShoeResponse items with total count."""
    shoe_repo = MagicMock()
    shoe_repo.list_shoes = AsyncMock(return_value=[sample_shoe])
    service = OrderService(mock_db, shoe_repo, MagicMock(), MagicMock())

    result = await service.list_shoes(name="air", size=42.0, in_stock=True)

    assert result.total == 1
    assert result.items[0].name == "Air Runner Pro"


async def test_order_service_create_order_success(
    mock_db: MagicMock,
    sample_shoe: Shoe,
    sample_order: Order,
) -> None:
    """create_order locks SKU, decrements stock, persists order, and commits."""
    shoe_repo = MagicMock()
    order_repo = MagicMock()
    shoe_repo.get_by_name_and_size = AsyncMock(return_value=sample_shoe)
    shoe_repo.decrement_stock = AsyncMock(return_value=True)
    order_repo.get_next_order_code = AsyncMock(return_value=sample_order.order_code)
    order_repo.create = AsyncMock(return_value=sample_order)
    service = OrderService(mock_db, shoe_repo, order_repo, MagicMock())

    payload = OrderCreateRequest(
        shoe_model="Air Runner Pro",
        size=42.0,
        customer_name="Bob Jones",
    )
    response = await service.create_order(payload)

    assert response.order_code == "ORD-1001"
    assert response.total_price == 120.0
    assert response.eligible_for_return is True
    mock_db.commit.assert_awaited_once()


async def test_order_service_create_order_not_found_and_out_of_stock(
    mock_db: MagicMock,
    sample_shoe: Shoe,
) -> None:
    """create_order raises ShoeNotFoundError or OutOfStockError and rolls back."""
    shoe_repo = MagicMock()
    service = OrderService(mock_db, shoe_repo, MagicMock(), MagicMock())
    payload = OrderCreateRequest(
        shoe_model="Unknown Shoe",
        size=42.0,
        customer_name="Alice",
    )

    shoe_repo.get_by_name_and_size = AsyncMock(return_value=None)
    with pytest.raises(ShoeNotFoundError):
        await service.create_order(payload)

    shoe_repo.get_by_name_and_size = AsyncMock(return_value=sample_shoe)
    shoe_repo.decrement_stock = AsyncMock(return_value=False)
    with pytest.raises(OutOfStockError):
        await service.create_order(payload)

    assert mock_db.rollback.await_count == 2


async def test_order_service_get_order_eligibility(
    mock_db: MagicMock,
    sample_order: Order,
) -> None:
    """get_order_by_code computes return eligibility from status and active returns."""
    order_repo = MagicMock()
    return_repo = MagicMock()
    order_repo.get_by_code = AsyncMock(return_value=sample_order)
    return_repo.has_active_return = AsyncMock(return_value=True)
    service = OrderService(mock_db, MagicMock(), order_repo, return_repo)

    active_resp = await service.get_order_by_code("ord-1001")
    assert active_resp.eligible_for_return is False
    assert "active" in (active_resp.ineligibility_reason or "").lower()

    sample_order.status = "returned"
    return_repo.has_active_return = AsyncMock(return_value=False)
    returned_resp = await service.get_order_by_code("ORD-1001")
    assert returned_resp.eligible_for_return is False
    assert "returned" in (returned_resp.ineligibility_reason or "")

    order_repo.get_by_code = AsyncMock(return_value=None)
    with pytest.raises(OrderNotFoundError):
        await service.get_order_by_code("ORD-9999")


async def test_return_service_create_return_and_errors(
    mock_db: MagicMock,
    sample_order: Order,
    sample_return: ReturnRequest,
) -> None:
    """ReturnService handles happy path, duplicates, races, and ineligible orders."""
    order_repo = MagicMock()
    return_repo = MagicMock()
    service = ReturnService(mock_db, order_repo, return_repo)
    payload = ReturnCreateRequest(order_code="ORD-1001", reason="The size is too small")

    order_repo.get_by_code = AsyncMock(return_value=sample_order)
    return_repo.has_active_return = AsyncMock(return_value=False)
    return_repo.get_next_return_code = AsyncMock(return_value="RET-2001")
    return_repo.create = AsyncMock(return_value=sample_return)
    created = await service.create_return(payload)
    assert created.return_code == "RET-2001"
    assert created.order_code == "ORD-1001"
    mock_db.commit.assert_awaited_once()

    return_repo.has_active_return = AsyncMock(return_value=True)
    with pytest.raises(DuplicateReturnRequestError):
        await service.create_return(payload)

    return_repo.has_active_return = AsyncMock(return_value=False)
    mock_db.commit = AsyncMock(side_effect=IntegrityError("stmt", {}, Exception("dup")))
    with pytest.raises(DuplicateReturnRequestError):
        await service.create_return(payload)

    sample_order.status = "cancelled"
    with pytest.raises(OrderNotEligibleForReturnError):
        await service.create_return(payload)

    order_repo.get_by_code = AsyncMock(return_value=None)
    with pytest.raises(OrderNotFoundError):
        await service.create_return(payload)


async def test_return_service_get_return_by_code(
    mock_db: MagicMock,
    sample_return: ReturnRequest,
) -> None:
    """get_return_by_code returns serialized return or raises ReturnNotFoundError."""
    return_repo = MagicMock()
    service = ReturnService(mock_db, MagicMock(), return_repo)

    return_repo.get_by_code = AsyncMock(return_value=sample_return)
    found = await service.get_return_by_code("ret-2001")
    assert found.return_code == "RET-2001"

    return_repo.get_by_code = AsyncMock(return_value=None)
    with pytest.raises(ReturnNotFoundError):
        await service.get_return_by_code("RET-9999")


async def test_chat_service_success_and_failures() -> None:
    """ChatService normalizes Rasa replies and wraps transport/payload errors."""
    http_client = MagicMock()
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = [
        {"text": "Hello!", "buttons": [{"title": "Order", "payload": "/order"}]},
        {"text": "   "},
    ]
    http_client.post = AsyncMock(return_value=response)
    service = ChatService(http_client, "http://rasa.test/webhooks/rest/webhook", 5.0)
    payload = ChatRequest(sender_id="s1", message="hi")

    result = await service.send_message(payload)
    assert len(result.messages) == 1
    assert result.messages[0].text == "Hello!"
    assert result.messages[0].buttons[0].payload == "/order"

    http_client.post = AsyncMock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ChatServiceUnavailableError):
        await service.send_message(payload)

    http_client.post = AsyncMock(return_value=response)
    response.json.return_value = {"unexpected": True}
    with pytest.raises(ChatServiceUnavailableError):
        await service.send_message(payload)
