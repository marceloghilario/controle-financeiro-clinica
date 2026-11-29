import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.auth import create_access_token  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _token(email: str, permissions: list[str] | None, role: str = "user") -> str:
    with SessionLocal() as db:
        user = models.User(
            email=email, name=email, role=role, status="active", permissions=permissions
        )
        db.add(user)
        db.commit()
        return create_access_token(user.id)


@pytest.fixture(scope="module")
def tokens() -> dict[str, str]:
    with SessionLocal() as db:
        plan = models.HealthPlan(name="Plano Teste")
        db.add(plan)
        db.flush()
        db.add(
            models.Patient(
                name="Paciente Teste",
                health_plan_id=plan.id,
                cpf="12345678900",
                beneficiary="CARD-1",
            )
        )
        db.commit()
    return {
        "gestao": _token("gestao@example.com", ["gestao"]),
        "financial": _token("financial@example.com", ["financial"]),
        "patient": _token("patient@example.com", ["patient"]),
    }


def _get(path: str, token: str):
    return client.get(path, headers={"Authorization": f"Bearer {token}"})


READ_PATHS = [
    "/api/patients",
    "/api/patients?nome=Paciente",
    "/api/patients/insurances",
    "/api/patients/1/weekly-plan",
    "/api/specialties",
    "/api/holidays?year=2026",
]


@pytest.mark.parametrize("path", READ_PATHS)
def test_gestao_can_read_allowed_paths(tokens, path):
    assert _get(path, tokens["gestao"]).status_code == 200


@pytest.mark.parametrize(
    "path", ["/api/invoices", "/api/receipts", "/api/specialty-prices", "/api/health-plans"]
)
def test_gestao_cannot_read_financial_data(tokens, path):
    assert _get(path, tokens["gestao"]).status_code == 403


def test_gestao_cannot_write(tokens):
    headers = {"Authorization": f"Bearer {tokens['gestao']}"}
    assert client.post("/api/specialties", json={"name": "X"}, headers=headers).status_code == 403
    assert client.delete("/api/patients/1", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/patients/1/weekly-plan",
            json={"day_of_week": 0, "specialty_id": 1, "sessions": 1},
            headers=headers,
        ).status_code
        == 403
    )


def test_gestao_cannot_list_users(tokens):
    assert _get("/api/users", tokens["gestao"]).status_code == 403


def test_other_apps_unchanged(tokens):
    assert _get("/api/invoices", tokens["financial"]).status_code == 200
    assert _get("/api/patients", tokens["patient"]).status_code == 403


def test_me_lists_gestao_app(tokens):
    body = _get("/api/auth/me", tokens["gestao"]).json()
    assert body["apps"] == ["gestao"]


def test_gestao_patient_list_hides_pii(tokens):
    body = _get("/api/patients", tokens["gestao"]).json()
    assert body[0]["name"] == "Paciente Teste"
    assert body[0]["cpf"] is None and body[0]["beneficiary"] is None
    full = _get("/api/patients", tokens["financial"]).json()
    assert full[0]["cpf"] == "12345678900" and full[0]["beneficiary"] == "CARD-1"
