"""Core application configuration, logging, and exception exports."""

from src.core.config import Settings, get_settings
from src.core.exceptions import (
    AppException,
    ChatServiceUnavailableError,
    DuplicateReturnRequestError,
    OrderNotEligibleForReturnError,
    OrderNotFoundError,
    OutOfStockError,
    ReturnNotFoundError,
    ShoeNotFoundError,
    register_exception_handlers,
)
from src.core.logging import configure_logging, get_logger

__all__ = [
    "AppException",
    "ChatServiceUnavailableError",
    "DuplicateReturnRequestError",
    "OrderNotEligibleForReturnError",
    "OrderNotFoundError",
    "OutOfStockError",
    "ReturnNotFoundError",
    "Settings",
    "ShoeNotFoundError",
    "configure_logging",
    "get_logger",
    "get_settings",
    "register_exception_handlers",
]
