from typing import Generic, Optional, TypeVar, Any
from pydantic import BaseModel, Field

T = TypeVar("T")


class APIResponseEnvelope(BaseModel, Generic[T]):
    """Standardized API success response wrapper."""
    status: str = Field(default="success", description="Status indicator: 'success' or 'error'")
    data: Optional[T] = Field(default=None, description="Response payload data")
    error: Optional[str] = Field(default=None, description="Error message, None on success")


class APIErrorEnvelope(BaseModel):
    """Standardized API error response wrapper."""
    status: str = Field(default="error", description="Error status indicator")
    data: Optional[Any] = Field(default=None, description="Always None on error")
    error: str = Field(..., description="High-level error summary")
    detail: Optional[Any] = Field(default=None, description="Detailed validation breakdown or trace info")

