"""Policy rules: one officer proposes, another approves."""
from fastapi import APIRouter

from ..store import packs
from .deps import Compliance, Db, Reader
from .models import NewPack

router = APIRouter()


@router.get("/policy")
def policy_versions(s: Db, _: Reader):
    return {"current": packs.current(s), "versions": packs.history(s)}


@router.post("/policy", status_code=201)
def propose_policy(body: NewPack, s: Db, who: Compliance):
    packs.propose(s, who, body.rules, body.reason)
    s.commit()
    return policy_versions(s, who)


@router.post("/policy/{pack_id}/approve")
def approve_policy(pack_id: str, s: Db, who: Compliance):
    packs.approve(s, who, pack_id)
    s.commit()
    return policy_versions(s, who)
