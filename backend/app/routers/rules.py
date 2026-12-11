"""Read-only access to rule values (legal and configurable values with their status)."""

from fastapi import APIRouter

from app import rules
from app.deps import DB, CurrentUser
from app.schemas import RuleValueOut

router = APIRouter(tags=["rules"])


@router.get("/rule-values", response_model=list[RuleValueOut])
def list_rule_values(db: DB, user: CurrentUser) -> list[RuleValueOut]:
    """All values with validity, source and status. Platform data, the same for everyone."""
    return [
        RuleValueOut(**{k: v for k, v in vars(r).items() if k != "id"})
        for r in rules.all_values(db)
    ]
