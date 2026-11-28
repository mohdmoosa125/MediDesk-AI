import pytest
from pydantic import ValidationError

from app.core.config import PLACEHOLDER_SECRET
from app.main import create_app
from tests.conftest import make_settings

STRONG_SECRET = "x" * 48


def test_development_defaults_are_accepted():
    settings = make_settings(app_env="development")

    assert settings.demo_mode is True
    assert settings.ai_provider == "mock"


def test_cors_origins_are_parsed_from_comma_separated_list():
    settings = make_settings(allowed_origins="http://a.test, http://b.test ,")

    assert settings.cors_origins == ["http://a.test", "http://b.test"]


@pytest.mark.parametrize(
    ("overrides", "expected_problem"),
    [
        ({"session_secret": PLACEHOLDER_SECRET}, "SESSION_SECRET"),
        ({"session_secret": "short"}, "SESSION_SECRET"),
        ({"demo_mode": True}, "DEMO_MODE"),
        ({"ai_provider": "mock"}, "AI_PROVIDER"),
        ({"allowed_origins": "*"}, "ALLOWED_ORIGINS"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"stt_provider": "mock"}, "STT_PROVIDER"),
        ({"ai_provider": "anthropic"}, "outside India"),
        ({"ai_base_url": "https://gateway.example"}, "AI_BASE_URL"),
        ({"ai_provider": "anthropic_bedrock", "ai_model": "global.anthropic.x"}, "India-only"),
        ({"ai_provider": "anthropic_bedrock", "ai_worker_enabled": False}, "AI_WORKER_ENABLED"),
        (
            {"migration_database_url": "postgresql+psycopg://nobody:x@db:5432/medidesk"},
            "MIGRATION_DATABASE_URL",
        ),
        ({"mfa_encryption_key": ""}, "MFA_ENCRYPTION_KEY"),
    ],
)
def test_production_refuses_unsafe_settings(overrides, expected_problem):
    safe = {
        "app_env": "production",
        "session_secret": STRONG_SECRET,
        "demo_mode": False,
        "ai_provider": "configured-provider",
        "allowed_origins": "https://clinic.example",
        "cookie_secure": True,
        "stt_provider": "disabled",
        "mfa_encryption_key": STRONG_SECRET,
        "migration_database_url": "postgresql+psycopg://owner:pw@db:5432/medidesk",
    }
    safe.update(overrides)

    with pytest.raises(ValidationError, match=expected_problem):
        make_settings(**safe)


def test_api_docs_are_disabled_in_production():
    from fastapi.testclient import TestClient

    settings = make_settings(
        app_env="production",
        session_secret=STRONG_SECRET,
        demo_mode=False,
        ai_provider="configured-provider",
        allowed_origins="https://clinic.example",
        cookie_secure=True,
        stt_provider="disabled",
        mfa_encryption_key=STRONG_SECRET,
        migration_database_url="postgresql+psycopg://owner:pw@db:5432/medidesk",
        ai_worker_enabled=False,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404


def test_api_docs_are_available_in_development(client):
    assert client.get("/api/v1/openapi.json").status_code == 200
