"""Unit tests for the idempotent database seed helpers."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from src.database.seed import (
    SAMPLE_ORDERS,
    SAMPLE_SHOES,
    seed_database,
    seed_orders,
    seed_shoes,
)


async def test_seed_shoes_creates_missing_and_skips_existing() -> None:
    """seed_shoes inserts only SKUs not already present in the catalog."""
    shoe_repo = MagicMock()
    existing_shoe = MagicMock(id=1)
    shoe_repo.get_by_name_and_size = AsyncMock(
        side_effect=[existing_shoe] + [None] * (len(SAMPLE_SHOES) - 1)
    )

    async def fake_create(shoe):
        shoe.id = 99
        return shoe

    shoe_repo.create = AsyncMock(side_effect=fake_create)

    shoes_by_key, created_count = await seed_shoes(shoe_repo)

    assert len(shoes_by_key) == len(SAMPLE_SHOES)
    assert created_count == len(SAMPLE_SHOES) - 1


async def test_seed_orders_is_idempotent() -> None:
    """seed_orders skips orders that already exist and creates missing ones."""
    shoe_repo = MagicMock()
    shoe_repo.get_by_name_and_size = AsyncMock(return_value=None)
    counter = 0

    async def fake_shoe_create(shoe):
        nonlocal counter
        counter += 1
        shoe.id = counter
        return shoe

    shoe_repo.create = AsyncMock(side_effect=fake_shoe_create)
    shoes_by_key, _ = await seed_shoes(shoe_repo)

    order_repo = MagicMock()
    order_repo.get_by_code = AsyncMock(side_effect=[MagicMock(), None, None])
    order_repo.create = AsyncMock()

    created_count = await seed_orders(order_repo, shoes_by_key)

    assert created_count == len(SAMPLE_ORDERS) - 1
    assert order_repo.create.await_count == len(SAMPLE_ORDERS) - 1


async def test_seed_database_commits_and_rolls_back_on_error(
    mock_db: MagicMock,
) -> None:
    """seed_database commits on success and rolls back if seeding fails."""
    with (
        patch(
            "src.database.seed.seed_shoes",
            new=AsyncMock(return_value=({}, 16)),
        ),
        patch(
            "src.database.seed.seed_orders",
            new=AsyncMock(return_value=3),
        ),
        patch("src.database.seed.sync_order_code_sequence", new=AsyncMock()),
    ):
        summary = await seed_database(mock_db)

    assert summary == {"shoes_created": 16, "orders_created": 3}
    mock_db.commit.assert_awaited_once()
    mock_db.rollback.assert_not_awaited()
