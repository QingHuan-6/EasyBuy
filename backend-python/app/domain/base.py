from pydantic import BaseModel, ConfigDict


class DomainModel(BaseModel):
    """Use Python field names internally and Go JSON tags on the wire."""

    model_config = ConfigDict(populate_by_name=True)

    def wire(self) -> dict:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)
