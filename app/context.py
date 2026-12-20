"""Shared strict shape, validated against the selected field at the request boundary."""

from pydantic import RootModel, StrictBool, StrictStr
from pydantic_core import PydanticCustomError

from app.fields import POLICIES, FieldId


class GenerationContext(RootModel[dict[str, StrictBool | StrictStr]]):
    def validate_policy(self, field: FieldId) -> None:
        policy = POLICIES[field]
        allowed = policy["context"]
        if (
            not allowed
            or any(k not in allowed or v not in allowed[k] for k, v in self.root.items())
            or not set(policy["required"]).issubset(self.root)
        ):
            raise PydanticCustomError("invalid_context", "Invalid generation context.")
        if field == FieldId.remarks:
            self.root.setdefault("actor", "student")

    def tokens(self, field: FieldId) -> tuple[str, ...]:
        policy = POLICIES[field]
        if subject := policy.get("draftSubject"):
            return (subject,)
        return tuple(t for k, t in policy["tokens"].items() if k in self.root)

    @property
    def has_details(self) -> bool:
        return bool(self.root.keys() - {"actor"})
