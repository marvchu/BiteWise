from datetime import datetime

from pydantic import BaseModel


class Provenance(BaseModel):
    source_id: int | None = None
    source_type: str | None = None
    source_url: str | None = None
    reliability: str | None = None
    verification_status: str | None = None
    last_checked: datetime | None = None
    restrictions: str | None = None
    availability_unconfirmed: bool = True
