import pytest


@pytest.fixture(autouse=True)
def _allow_test_client_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Starlette's TestClient calls the app as http://testserver."""
    monkeypatch.setenv("VIGILO_ALLOWED_HOSTS", "testserver")
