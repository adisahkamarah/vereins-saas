from fastapi.testclient import TestClient

from app.main import app

PASSWORD = "correct-horse-battery-staple"


def new_client() -> TestClient:
    return TestClient(app, headers={"X-Requested-With": "test"})


def signed_in(email: str, name: str = "Test User") -> TestClient:
    c = new_client()
    r = c.post("/auth/register", json={"email": email, "name": name, "password": PASSWORD})
    assert r.status_code == 201, r.text
    r = c.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


def create_org(c: TestClient, name: str = "TSV Musterstadt e.V.") -> str:
    r = c.post("/orgs", json={"name": name, "legal_form": "ev", "is_nonprofit": True})
    assert r.status_code == 201, r.text
    org_id = r.json()["id"]
    c.headers["X-Org-Id"] = org_id
    return org_id
