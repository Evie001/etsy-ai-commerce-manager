import io
import os
import tempfile
from datetime import date
from decimal import Decimal

os.environ["ACM_ENVIRONMENT"] = "test"
os.environ.setdefault("ACM_DATABASE_URL", "postgresql+psycopg://acm:acm_dev@127.0.0.1:5433/acm_test")
assert "test" in os.environ["ACM_DATABASE_URL"].rsplit("/", 1)[1], "refusing to run tests against a non-test database"  # noqa: S101
os.environ["ACM_STORAGE_PATH"] = tempfile.mkdtemp(prefix="acm-test-")
os.environ["ACM_JOB_BACKEND"] = "inline"
# A developer .env must not influence results (environment variables win over the file).
os.environ["ACM_SECRET_KEY"] = "dev-only-insecure-secret-change-me"
os.environ["ACM_ENCRYPTION_KEY"] = ""
os.environ["ACM_ALLOW_LIVE_ACTIONS"] = "false"
os.environ["ACM_RATE_LIMIT_PER_MINUTE"] = "100000"

import pytest  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from alembic import command  # noqa: E402
from app.api import deps  # noqa: E402
from app.core.config import BACKEND_DIR, get_config  # noqa: E402
from app.core.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, LedgerEntry, utcnow  # noqa: E402
from app.services import finance, http, jobs, seed  # noqa: E402
from app.services import settings as S  # noqa: E402

jobs.run_sync = True


@pytest.fixture(scope="session", autouse=True)
def schema():
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
    command.upgrade(AlembicConfig(str(BACKEND_DIR / "alembic.ini")), "head")
    yield


@pytest.fixture(autouse=True)
def clean(schema, monkeypatch, request):
    monkeypatch.setattr(http, "sleep", lambda s: None)
    monkeypatch.setattr(deps, "limiter", deps.limiter)
    deps.limiter._hits.clear()
    with engine.begin() as c:
        c.execute(text("truncate " + ",".join(t.name for t in Base.metadata.sorted_tables) + " cascade"))
    # Never reach a real local Ollama from tests; tests that need models install fakes.
    from app.services.ai import local
    monkeypatch.setattr(local, "installed", lambda force=False: [])
    with SessionLocal() as s:
        seed.seed(s)
        # Most tests exercise the optional paid integrations, which only run with Free Mode off. test_free_mode.py switches it on.
        S.save(s, S.FreeMode(enabled=False))
        # ...and they need Commercial Mode, because Development Mode (the real default) blocks every live write and paid call.
        # test_free_mode.py and test_v3.py switch back to Development Mode to test that lock.
        S.save(s, S.Business(mode="commercial"))
        # ...and, for the same reason, with a recorded test deposit and room in the software budget: paid AI and data are real
        # money in every workspace and are checked against the real workspace's money. The V2/V3 suites test the money rules
        # and start from the true defaults instead (nothing recorded, no limit set).
        if request.module.__name__.rsplit(".", 1)[-1] not in ("test_v2", "test_v3"):
            S.save(s, S.Capital(software_budget=Decimal(100)))
            s.commit()
            seed_capital(s)
        s.commit()
    get_config().allow_live_actions = False
    yield
    get_config().allow_live_actions = False


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def fx(db):
    """1 USD = 10 MAD keeps hand calculations readable. A test value, not a market rate."""
    finance.set_fx(db, "USD", "MAD", Decimal(10), "test", date(2026, 1, 1))
    db.commit()


@pytest.fixture
def anon():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(anon):
    r = anon.post("/api/auth/setup", json={"email": "owner@example.com", "password": "correct horse battery"})
    assert r.status_code == 200, r.text
    anon.headers["x-csrf-token"] = anon.cookies["acm_csrf"]
    return anon


@pytest.fixture
def simulated_ai(db):
    r = S.load(db, S.AiRouting)
    r.allow_simulated = True
    # Tests must not reach a developer's local Ollama.
    r.tiers = {k: [m for m in v if not m.startswith("ollama/")] for k, v in r.tiers.items()}
    S.save(db, r)
    db.commit()


def seed_capital(db, amount=1000):
    """A recorded test deposit in the real workspace (test database only)."""
    finance.post(db, environment="live", category="capital", amount=Decimal(amount), currency="USD", occurred_at=utcnow(),
                 source="test", description="test deposit")
    db.commit()


OWNER_LIMITS = {"reserve_minimum": Decimal(80), "listing_budget": Decimal(5), "experiment_budget": Decimal(5),
                "contingency_budget": Decimal(10), "advertising_budget": Decimal(0), "software_budget": Decimal(0)}


def owner_limits(db, env="simulation", deposit=100, **limits):
    """An owner who recorded money put in and chose a reserve and budgets. Nothing like this exists by default."""
    if deposit:
        finance.post(db, environment=env, category="capital", amount=Decimal(deposit), currency="USD", occurred_at=utcnow(),
                     nature="actual" if env == "live" else "simulated", source="test", description="test deposit")
    S.save(db, S.Capital(**{**OWNER_LIMITS, **limits}))
    db.commit()


def set_live(db, **automation):
    g, a = S.load(db, S.General), S.load(db, S.Automation)
    g.workspace = "live"
    if not db.scalar(select(LedgerEntry.id).where(LedgerEntry.environment == "live", LedgerEntry.category == "capital").limit(1)):
        seed_capital(db)  # only recorded deposits are spendable in the real workspace
    a.live_actions_enabled = True
    for k, v in automation.items():
        setattr(a, k, v)
    S.save(db, g)
    S.save(db, a)
    db.commit()
    get_config().allow_live_actions = True


def png(w=600, h=600, color=(200, 30, 30, 255), fmt="PNG", mode="RGBA") -> bytes:
    b = io.BytesIO()
    Image.new(mode, (w, h), color if mode == "RGBA" else color[:3]).save(b, fmt)
    return b.getvalue()


CONTRIB = "I chose the wording, the layout and the palette, and refined the spacing by hand."
