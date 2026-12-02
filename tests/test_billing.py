"""Billing access checks that never contact a payment provider."""

import pytest
from sqlalchemy import select

from app.api.main import app
from app.core.database import Subscription, User
from app.services.auth import get_current_user


async def _set_test_user(client, role: str):
    user = User(
        id=f"billing-{role}",
        email=f"billing-{role}@example.test",
        hashed_password="not-a-real-password-hash",
        is_active=True,
        organization_role=role,
        organization_id="billing-test-org",
    )

    async def override_current_user():
        return user

    app.dependency_overrides[get_current_user] = override_current_user


@pytest.mark.asyncio
async def test_member_cannot_subscribe(client):
    await _set_test_user(client, "member")
    plans_response = await client.get("/api/v1/billing/plans")
    assert plans_response.status_code == 200
    paid_plan = next(plan for plan in plans_response.json() if plan["tier"] == "pro")

    response = await client.post(
        "/api/v1/billing/subscribe", json={"plan_id": paid_plan["id"]}
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_cannot_activate_paid_plan_without_payment_confirmation(
    client, db_session
):
    await _set_test_user(client, "admin")
    plans_response = await client.get("/api/v1/billing/plans")
    assert plans_response.status_code == 200
    paid_plan = next(plan for plan in plans_response.json() if plan["tier"] == "pro")

    response = await client.post(
        "/api/v1/billing/subscribe", json={"plan_id": paid_plan["id"]}
    )

    assert response.status_code == 501
    assert "payment confirmation" in response.json()["detail"]
    assert await db_session.scalar(select(Subscription.id)) is None
