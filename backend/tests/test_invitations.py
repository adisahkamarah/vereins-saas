from sqlalchemy import text

from app import mail
from tests.helpers import add_member, create_org, invite, new_client, register, signed_in


def test_invitation_mail_contains_link_with_token_in_fragment():
    owner = signed_in("o@example.org", "Olga Owner")
    create_org(owner, "SV Grün-Weiß e.V.")
    invite(owner, "neu@example.org", "kassenwart")
    m = mail.OUTBOX[-1]
    assert m.to == "neu@example.org"
    assert "SV Grün-Weiß e.V." in m.subject
    assert "http://web.test/invite#token=" in m.body
    assert "Olga Owner" in m.body


def test_preview_and_accept_flow():
    owner = signed_in("o@example.org")
    org_id = create_org(owner)
    token = invite(owner, "neu@example.org", "kassenwart")

    anon = new_client()
    p = anon.post("/invitations/preview", json={"token": token})
    assert p.status_code == 200
    assert p.json()["email"] == "neu@example.org" and p.json()["role_name"] == "Kassenwart"
    # Accepting requires a session.
    assert anon.post("/invitations/accept", json={"token": token}).status_code == 401

    member = signed_in("neu@example.org")
    r = member.post("/invitations/accept", json={"token": token})
    assert r.status_code == 200 and r.json()["org_id"] == org_id
    assert [o["role_key"] for o in member.get("/orgs").json()] == ["kassenwart"]
    # Single use.
    assert member.post("/invitations/accept", json={"token": token}).status_code == 400
    assert anon.post("/invitations/preview", json={"token": token}).status_code == 400


def test_invitation_bound_to_email():
    owner = signed_in("o@example.org")
    create_org(owner)
    token = invite(owner, "right@example.org", "mitarbeiter")
    wrong = signed_in("wrong@example.org")
    r = wrong.post("/invitations/accept", json={"token": token})
    assert r.status_code == 403 and r.json()["detail"] == "invitation_email_mismatch"
    assert wrong.get("/orgs").json() == []


def test_list_and_revoke():
    owner = signed_in("o@example.org")
    create_org(owner)
    token = invite(owner, "a@example.org", "mitarbeiter")
    invs = owner.get("/org/invitations").json()
    assert [i["email"] for i in invs] == ["a@example.org"]
    assert "token" not in str(invs).lower()  # tokens are never returned by the API
    assert owner.delete(f"/org/invitations/{invs[0]['id']}").status_code == 204
    assert owner.get("/org/invitations").json() == []
    a = signed_in("a@example.org")
    assert a.post("/invitations/accept", json={"token": token}).status_code == 400


def test_duplicate_open_invitation_and_existing_member():
    owner = signed_in("o@example.org")
    create_org(owner)
    invite(owner, "a@example.org", "mitarbeiter")
    r = owner.post("/org/invitations", json={"email": "A@example.org", "role_key": "mitarbeiter"})
    assert r.status_code == 409 and r.json()["detail"] == "invitation_pending"
    r = owner.post("/org/invitations", json={"email": "o@example.org", "role_key": "mitarbeiter"})
    assert r.status_code == 409 and r.json()["detail"] == "already_member"


def test_expired_invitation_rejected(owner_engine):
    owner = signed_in("o@example.org")
    create_org(owner)
    token = invite(owner, "late@example.org", "mitarbeiter")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE invitations SET expires_at = now() - interval '1 minute'"))
    late = signed_in("late@example.org")
    assert late.post("/invitations/accept", json={"token": token}).status_code == 400


def test_cannot_invite_into_role_with_more_rights():
    owner = signed_in("o@example.org")
    create_org(owner)
    helper_role = owner.post(
        "/org/roles",
        json={
            "name": "Einlader",
            "permissions": ["users.manage", "roles.read", "departments.read"],
        },
    ).json()
    inviter = add_member(owner, "inviter@example.org", helper_role["key"])
    r = inviter.post("/org/invitations", json={"email": "x@example.org", "role_key": "vorstand"})
    assert r.status_code == 403 and r.json()["detail"] == "cannot_grant_unheld_permission"
    r = inviter.post("/org/invitations", json={"email": "x@example.org", "role_key": "mitarbeiter"})
    assert r.status_code == 201


def test_invitations_are_tenant_isolated():
    a = signed_in("a@club-a.de")
    org_a = create_org(a, "Club A")
    invite(a, "x@example.org", "mitarbeiter")
    b = signed_in("b@club-b.de")
    create_org(b, "Club B")
    assert b.get("/org/invitations").json() == []
    inv_a = a.get("/org/invitations").json()[0]["id"]
    assert b.delete(f"/org/invitations/{inv_a}").status_code == 404
    b.headers["X-Org-Id"] = org_a
    assert b.get("/org/invitations").status_code == 403


def test_garbage_token():
    c = new_client()
    register(c, "z@example.org")
    assert c.post("/invitations/preview", json={"token": "x" * 43}).status_code == 400
