"""Schemas for the admin fault-injection endpoints."""

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.routing.faults import MAX_DELAY_MS, MAX_STATUS, MIN_STATUS, Fault


class FaultIn(BaseModel):
    """Fault to activate, validated like ``Fault`` so errors name the offending field."""

    # Declared before status_code so that field's validator can see it.
    timeout: bool = False
    status_code: int | None = Field(
        default=None, ge=MIN_STATUS, le=MAX_STATUS, validate_default=True
    )
    delay_ms: int = Field(default=0, ge=0, le=MAX_DELAY_MS)
    times: int | None = Field(default=None, ge=1)
    after_chunks: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Fail a streaming response after this many upstream chunks instead of before "
            "the call. Needs status_code or timeout. Non-streaming requests ignore the fault."
        ),
    )

    @field_validator("status_code")
    @classmethod
    def _exactly_one_failure(cls, value: int | None, info: ValidationInfo) -> int | None:
        # "timeout" is absent from info.data if it was itself invalid.
        if "timeout" in info.data and (value is None) != info.data["timeout"]:
            raise ValueError("exactly one of status_code or timeout=true is required")
        return value

    def to_fault(self) -> Fault:
        return Fault(
            status_code=self.status_code,
            timeout=self.timeout,
            delay_ms=self.delay_ms,
            times=self.times,
            after_chunks=self.after_chunks,
        )


class FaultOut(BaseModel):
    """An active fault on a deployment."""

    deployment: str
    status_code: int | None
    timeout: bool
    delay_ms: int
    after_chunks: int | None
    remaining_times: int | None  # None = until removed

    @classmethod
    def from_fault(cls, deployment: str, fault: Fault) -> "FaultOut":
        return FaultOut(
            deployment=deployment,
            status_code=fault.status_code,
            timeout=fault.timeout,
            delay_ms=fault.delay_ms,
            after_chunks=fault.after_chunks,
            remaining_times=fault.times,
        )


class FaultList(BaseModel):
    data: list[FaultOut]
