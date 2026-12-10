import re

from fastapi.testclient import TestClient

from app import mail
from app.main import app

PASSWORD = "correct-horse-battery-staple"


def new_client() -> TestClient:
    return TestClient(app, headers={"X-Requested-With": "test"})


def register(c: TestClient, email: str, name: str = "Test User") -> None:
    r = c.post("/auth/register", json={"email": email, "name": name, "password": PASSWORD})
    assert r.status_code == 201, r.text


def signed_in(email: str, name: str = "Test User") -> TestClient:
    c = new_client()
    register(c, email, name)
    r = c.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


def create_org(c: TestClient, name: str = "TSV Musterstadt e.V.") -> str:
    r = c.post("/orgs", json={"name": name, "legal_form": "ev", "is_nonprofit": True})
    assert r.status_code == 201, r.text
    org_id = r.json()["id"]
    c.headers["X-Org-Id"] = org_id
    return org_id


def last_token(to: str, kind: str = "invite") -> str:
    """Token from the last captured e-mail to `to` (kind: invite | reset-password)."""
    for m in reversed(mail.OUTBOX):
        if m.to == to:
            match = re.search(rf"/{kind}#token=([\w-]+)", m.body)
            if match:
                return match.group(1)
    raise AssertionError(f"no {kind} mail to {to}")


def invite(owner: TestClient, email: str, role_key: str) -> str:
    r = owner.post("/org/invitations", json={"email": email, "role_key": role_key})
    assert r.status_code == 201, r.text
    return last_token(email)


def add_user(owner: TestClient, email: str, role_key: str, name: str = "Colleague") -> TestClient:
    """Invite `email`, sign them up and accept. Returns their client, set to the org."""
    token = invite(owner, email, role_key)
    member = signed_in(email, name)
    r = member.post("/invitations/accept", json={"token": token})
    assert r.status_code == 200, r.text
    member.headers["X-Org-Id"] = owner.headers["X-Org-Id"]
    return member
