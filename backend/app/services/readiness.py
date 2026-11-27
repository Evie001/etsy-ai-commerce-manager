"""Business Launch Readiness: evidence-based checks, never a decorative percentage.

Each item is evaluated from the real system state or from recorded test results (JUnit files written by
`scripts/verify.ps1` into `verification/`). A test that was not run is "Not tested", never "Passed".

Statuses: passed, failed, not_tested, awaiting_credentials, owner_action, deferred (production verification that cannot be done
without real accounts or money), not_applicable. Critical items must be passed, deferred (disclosed as a risk) or not
applicable before Commercial Mode can be activated.
"""
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core.config import BACKEND_DIR, get_config
from ..models import FeeRule, FxRate, Observation, Shop, User, Workflow, utcnow
from . import settings as S
from .platform import get_credential

VERIFY_DIR = BACKEND_DIR.parent / "verification"
LABEL = {"passed": "Passed", "failed": "Failed", "not_tested": "Not tested", "awaiting_credentials": "Awaiting credentials",
         "owner_action": "Requires owner action", "deferred": "Deferred production verification", "not_applicable": "Not applicable"}
ACCEPTABLE = ("passed", "deferred", "not_applicable")
CATEGORIES = [("application", "Application"), ("financial", "Financial"), ("intelligence", "Intelligence"), ("product", "Product"),
              ("execution", "Execution"), ("growth", "Growth and learning")]


# ---- recorded test evidence ------------------------------------------------------------------------
def _junit() -> dict[str, Any]:
    """{test name: status} plus the time of each suite file, from every JUnit file in verification/."""
    tests: dict[str, str] = {}
    when: dict[str, str] = {}
    for f in sorted(VERIFY_DIR.glob("*.xml")) if VERIFY_DIR.exists() else []:
        try:
            root = ET.parse(f).getroot()  # noqa: S314 - files written by our own test runner
        except ET.ParseError:
            continue
        when[f.name] = datetime.fromtimestamp(f.stat().st_mtime, UTC).isoformat()
        for tc in root.iter("testcase"):
            name = f"{tc.get('classname', '')}::{tc.get('name', '')}"
            bad = tc.find("failure") is not None or tc.find("error") is not None
            skipped = tc.find("skipped") is not None
            tests[name] = "failed" if bad else "skipped" if skipped else "passed"
    return {"tests": tests, "files": when}


@dataclass
class Item:
    key: str
    category: str
    label: str
    critical: bool
    check: Callable[[Session, dict], tuple[str, str]] | None = None  # -> (status, evidence)
    tests: tuple[str, ...] = ()
    resolution: str = ""
    risk: str = ""  # disclosed production risk when deferred
    extra: dict = field(default_factory=dict)


def _from_tests(patterns: tuple[str, ...], ev: dict) -> tuple[str, str]:
    hits = {n: s for n, s in ev["tests"].items() if any(p in n for p in patterns)}
    if not ev["tests"]:
        return "not_tested", "No recorded test run. Run scripts\\verify.ps1."
    if not hits:
        return "not_tested", "No recorded test covers this yet."
    failed = [n for n, s in hits.items() if s == "failed"]
    if failed:
        return "failed", f"{len(failed)} of {len(hits)} tests failed: " + ", ".join(n.split("::")[-1] for n in failed[:3])
    ran = [n for n, s in hits.items() if s == "passed"]
    if not ran:
        return "not_tested", "The covering tests were skipped."
    return "passed", f"{len(ran)} recorded tests passed (" + ", ".join(sorted({n.split('::')[-1] for n in ran})[:3]) + (", …" if len(ran) > 3 else "") + ")"


# ---- state checks --------------------------------------------------------------------------------
def _db(db: Session, ev: dict) -> tuple[str, str]:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    head = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini"))).get_current_head()
    cur = db.execute(text("select version_num from alembic_version")).scalar()
    return ("passed", f"Database at migration {cur} (latest)") if cur == head else ("failed", f"Database at {cur}, latest is {head}")


def _backup(db: Session, ev: dict) -> tuple[str, str]:
    folder = BACKEND_DIR.parent / "backups"
    dumps = sorted(folder.glob("*.dump"), key=lambda p: p.stat().st_mtime) if folder.exists() else []
    if not dumps:
        return "owner_action", "No backup file found. Run scripts\\backup.ps1."
    age = (datetime.now(UTC) - datetime.fromtimestamp(dumps[-1].stat().st_mtime, UTC)).days
    verified = (folder / "last-verified.txt").exists()
    if age > 7:
        return "owner_action", f"Newest backup is {age} days old. Run scripts\\backup.ps1."
    return ("passed" if verified else "owner_action",
            f"Backup {dumps[-1].name}, {age} days old" + ("; restore verified" if verified else "; restore not verified (scripts\\backup.ps1 -VerifyOnly)"))


def _auth(db: Session, ev: dict) -> tuple[str, str]:
    owners = db.scalar(select(func.count()).select_from(User).where(User.role == "owner", User.is_active)) or 0
    status, e = _from_tests(("test_security",), ev)
    return (status if owners else "owner_action", f"{owners} owner account(s). {e}")


def _secrets(db: Session, ev: dict) -> tuple[str, str]:
    cfg = get_config()
    if not cfg.encryption_key:
        return "owner_action", "No encryption key configured: stored credentials would use the development key."
    return _from_tests(("test_security",), ev)


def _workflows(db: Session, ev: dict) -> tuple[str, str]:
    stuck = db.scalar(select(func.count()).select_from(Workflow).where(Workflow.status == "running",
                                                                        Workflow.updated_at < utcnow() - timedelta(hours=2))) or 0
    s, e = _from_tests(("restart_continues", "recover"), ev)
    return ("failed", f"{stuck} workflow(s) running for over 2 hours. {e}") if stuck else (s, e)


def _fees(db: Session, ev: dict) -> tuple[str, str]:
    g = S.load(db, S.General)
    rules = list(db.scalars(select(FeeRule).where(FeeRule.country == g.seller_country, FeeRule.enabled, FeeRule.effective_to.is_(None))))
    unverified = [r.label for r in rules if r.verification not in ("official", "user")]
    if not rules:
        return "failed", f"No fee rules for {g.seller_country}."
    if unverified:
        return "owner_action", "Not confirmed by Etsy: " + "; ".join(unverified) + ". Check them against your first Etsy statement or Etsy's fee page."
    return "passed", f"{len(rules)} fee rules, all confirmed (official or checked by you)."


def _fx(db: Session, ev: dict) -> tuple[str, str]:
    g = S.load(db, S.General)
    if g.listing_currency == g.payout_currency == g.reporting_currency:
        return "not_applicable", "All currencies are the same."
    row = db.scalar(select(FxRate).order_by(FxRate.as_of.desc()).limit(1))
    if row is None:
        return "owner_action", "No exchange rate recorded. Use Finance & Risk > Exchange rates."
    age = (utcnow().date() - row.as_of).days
    return ("passed" if age <= 7 else "owner_action"), f"Latest rate {row.base}/{row.quote} from {row.as_of} ({age} days old, {row.source})"


def _sources(db: Session, ev: dict) -> tuple[str, str]:
    n = db.scalar(select(func.count()).select_from(Observation).where(Observation.environment == "live")) or 0
    return ("passed", f"{n} real market observations stored.") if n else ("owner_action", "No real market observation yet. Run a collection or import research in the real workspace.")


def _etsy(db: Session, ev: dict) -> tuple[str, str]:
    if not get_credential(db, "etsy"):
        return "awaiting_credentials", "No Etsy developer key. Settings > Etsy explains how to register a free app."
    shop = db.scalar(select(Shop).where(Shop.environment == "live", Shop.status == "connected").limit(1))
    if not shop:
        return "owner_action", "Key saved; connect the shop in Settings > Etsy."
    from .integrations import verification
    v = verification(db, "etsy") or {}
    if v.get("last_ok_at"):
        return "passed", f"Shop {shop.name} connected; real read access verified on {v['last_ok_at'][:10]}."
    return "owner_action", f"Shop {shop.name} connected, but no real read check has succeeded yet. Use Check connection in Settings > Integrations."


def _capital(db: Session, ev: dict) -> tuple[str, str]:
    from .business import recorded_capital
    return ("passed", "A real capital deposit is recorded.") if recorded_capital(db) else (
        "owner_action", "Record the real starting capital when you decide to start. The $100 is a plan until then.")


def _dev_lock(db: Session, ev: dict) -> tuple[str, str]:
    return _from_tests(("development_mode", "test_v3"), ev)


ITEMS: list[Item] = [
    # application
    Item("db", "application", "Database and migrations", True, _db, resolution="Start the app once with Start.cmd; it applies migrations."),
    Item("backup", "application", "Backups and restoration", True, _backup, resolution="Run scripts\\backup.ps1, then scripts\\backup.ps1 -VerifyOnly <file>."),
    Item("auth", "application", "Authentication and roles", True, _auth, resolution="Run scripts\\verify.ps1."),
    Item("secrets", "application", "Credential encryption and security tests", True, _secrets, resolution="Keep .env with its encryption key backed up."),
    Item("errors", "application", "Error handling and safe failures", False, tests=("unexpected_errors", "http_retry", "timeout"), resolution="Run scripts\\verify.ps1."),
    Item("recovery", "application", "Workflow recovery after a restart", True, _workflows, resolution="Open Activity Logs and resume or cancel stuck work."),
    # financial
    Item("capital_authority", "financial", "Single capital authority and reserve enforcement", True, tests=("test_v3", "reserve", "capital"), resolution="Run scripts\\verify.ps1."),
    Item("dev_lock", "financial", "Development Mode blocks every real charge", True, _dev_lock, resolution="Run scripts\\verify.ps1."),
    Item("budgets", "financial", "Budget enforcement and reservations", True, tests=("budget", "reservation", "concurrent"), resolution="Run scripts\\verify.ps1."),
    Item("fees", "financial", "Fee rules verified", True, _fees, resolution="Finance & Risk > Fees: confirm each rule against Etsy, then mark it official.",
         risk="Some Etsy fees are taken from third parties or Etsy Help excerpts; the first statement may differ."),
    Item("fx", "financial", "Exchange rates", True, _fx, resolution="Finance & Risk > Exchange rates."),
    Item("stress", "financial", "Financial stress testing", False, tests=("scenario", "stress"), resolution="Run scripts\\verify.ps1."),
    Item("accounting", "financial", "Expense and payout accounting against a real Etsy statement", True,
         lambda db, ev: ("deferred", "Needs a real Etsy statement; tested with fixtures only."),
         risk="The Etsy ledger type mapping has only been tested with fixtures, not with a real statement.", resolution="Import your first real statement and compare."),
    Item("capital_recorded", "financial", "Real starting capital recorded", True, _capital, resolution="Finance & Risk > Capital & budgets > Record a capital deposit (real workspace)."),
    # intelligence
    Item("sources", "intelligence", "Permitted data sources with real observations", False, _sources, resolution="Opportunity Intelligence > Find My Next Business Opportunity in the real workspace."),
    Item("imports", "intelligence", "Research imports with provenance", False, tests=("import", "provenance"), resolution="Run scripts\\verify.ps1."),
    Item("evaluation", "intelligence", "Opportunity evaluation, gates and no-recommendation outcome", True, tests=("gates", "concludes_nothing", "filters"), resolution="Run scripts\\verify.ps1."),
    Item("missing", "intelligence", "Missing data shown, never invented", True, tests=("invents_nothing", "no_evidence", "what_kind_of_information"), resolution="Run scripts\\verify.ps1."),
    Item("adversarial", "intelligence", "Adversarial evaluation of every idea", False, tests=("adversarial",), resolution="Phase D of the roadmap."),
    # product
    Item("generation", "product", "Digital product generation", True, tests=("digital_planner", "budget_workbook", "digital_product_flow"), resolution="Run scripts\\verify.ps1."),
    Item("spec", "product", "Product specifications reviewed before production", False, tests=("specification",), resolution="Phase E of the roadmap."),
    Item("quality", "product", "Product-specific quality checks", True, tests=("low_resolution", "quality", "formula"), resolution="Run scripts\\verify.ps1."),
    Item("originality", "product", "Human creative contribution required", True, tests=("human_contribution",), resolution="Run scripts\\verify.ps1."),
    Item("package", "product", "Complete product package export", False, tests=("package_export",), resolution="Phase E of the roadmap."),
    # execution
    Item("etsy", "execution", "Etsy integration configured", True, _etsy, resolution="Settings > Etsy."),
    Item("etsy_live", "execution", "Real Etsy draft and publication", True,
         lambda db, ev: ("deferred", "Tested only with simulated Etsy responses; never run against a real shop (each publication costs a listing fee)."),
         risk="Publishing has only been tested against mocked Etsy responses; the first real publication may reveal differences.",
         resolution="After activation, publish one listing and verify it in Shop Manager."),
    Item("listing_prep", "execution", "Listing preparation and compliance checks", True, tests=("listing_field_rules", "policy_rules", "ip_scan", "protected_term"), resolution="Run scripts\\verify.ps1."),
    Item("approval", "execution", "Human approval and publishing safeguards", True, tests=("unapproved_listing", "change_after", "automation_can_never_publish", "never_duplicates"), resolution="Run scripts\\verify.ps1."),
    Item("suppliers_live", "execution", "Real supplier product and order", False,
         lambda db, ev: ("deferred", "Tested only with simulated supplier responses; never run for real (a real order costs money)."), risk="Supplier orders were tested with mocked APIs only.",
         resolution="Only needed for print on demand; order one sample after activation if you choose POD."),
    Item("fallback", "execution", "Manual publishing fallback (export)", False, tests=("listings_export", "package_export"), resolution="Run scripts\\verify.ps1."),
    # growth
    Item("marketing", "growth", "Organic marketing content", False, tests=("marketing",), resolution="Run scripts\\verify.ps1."),
    Item("performance", "growth", "Performance import and evidence rules", False, tests=("more_evidence", "suggests_improving"), resolution="Run scripts\\verify.ps1."),
    Item("experiments", "growth", "Experiment tracking", False, tests=("experiment",), resolution="Run scripts\\verify.ps1."),
    Item("decisions", "growth", "Historical decision storage", False, tests=("decisions_keep",), resolution="Run scripts\\verify.ps1."),
]


# Why an item matters and how to act on it, in the order a beginner should handle them. Presentation only:
# statuses and the activation gate are computed above and are not changed by this ordering.
WHY = {"backup": "A verified backup is the only way back if the database or this computer fails.",
       "fees": "Profit and publishing decisions rely on these fees; unconfirmed fees may make every figure wrong.",
       "fx": "Moroccan fees and payouts are in dirhams; an old rate distorts every profit figure.",
       "recovery": "Work that stopped half-way should be resumed or cancelled before anything else.",
       "db": "The app cannot run correctly on an outdated database."}
ACTION = {"backup": {"label": "How to back up", "command": "powershell -ExecutionPolicy Bypass -File scripts\\backup.ps1"},
          "fees": {"label": "Review fees", "href": "/finance?tab=fees"}, "fx": {"label": "Update the rate", "href": "/finance?tab=fx"},
          "recovery": {"label": "Open activity log", "href": "/activity?tab=jobs"}, "etsy": {"label": "Open integrations", "href": "/settings/integrations"},
          "capital_recorded": {"label": "Finance & Risk", "href": "/finance?tab=capital"}}
LATER = {"capital_recorded": "Only when you decide to start for real, after every other check.",
         "etsy": "Only needed for a real shop; the practice workspace works without it."}


def next_steps(flat: list[dict[str, Any]]) -> dict[str, Any]:
    def step(i: dict[str, Any]) -> dict[str, Any]:
        return {"key": i["key"], "title": i["label"], "status": i["status"], "status_label": i["status_label"],
                "why": WHY.get(i["key"], i["evidence"]), "resolution": i["resolution"], "action": ACTION.get(i["key"])}
    now: list[dict[str, Any]] = [step(i) for i in flat if i["status"] == "failed" and i["critical"]]
    untested = [i for i in flat if i["status"] == "not_tested"]
    if untested:
        now.append({"key": "tests", "title": f"Run the automated checks ({len(untested)} checks have no recorded result)", "status": "not_tested",
                    "status_label": LABEL["not_tested"], "count": len(untested),
                    "why": "Most checks are proven by the automated tests. Until they are run and recorded, those checks stay “Not tested”.",
                    "resolution": "Run the verification script; it costs nothing and touches no real account.",
                    "action": {"label": "Command to run", "command": "powershell -ExecutionPolicy Bypass -File scripts\\verify.ps1"}})
    now += [step(i) for i in flat if i["status"] == "owner_action" and i["key"] not in LATER]
    later = [step(i) | {"why": LATER[i["key"]]} for i in flat if i["key"] in LATER and i["status"] not in ACCEPTABLE]
    later += [step(i) | {"why": "Verified only after you activate Commercial Mode, with a real account."} for i in flat if i["status"] == "deferred"]
    return {"first": now[0] if now else None, "now": now, "later": later}


def report(db: Session) -> dict[str, Any]:
    ev = _junit()
    cats = []
    for key, label in CATEGORIES:
        items = []
        for it in (i for i in ITEMS if i.category == key):
            try:
                status, evidence = it.check(db, ev) if it.check else _from_tests(it.tests, ev)
            except Exception as e:  # a check that cannot run is not a pass
                status, evidence = "failed", f"Check could not run: {str(e)[:200]}"
            items.append({"key": it.key, "label": it.label, "critical": it.critical, "status": status, "status_label": LABEL[status],
                          "evidence": evidence, "resolution": "" if status in ("passed", "not_applicable") else it.resolution,
                          "blocking": it.critical and status not in ACCEPTABLE, "risk": it.risk if status == "deferred" else ""})
        cats.append({"key": key, "label": label, "items": items})
    flat = [i for c in cats for i in c["items"]]
    applicable = [i for i in flat if i["status"] != "not_applicable"]
    passed = [i for i in applicable if i["status"] == "passed"]
    blocking = [i for i in flat if i["blocking"]]
    pct = round(len(passed) / len(applicable) * 100) if applicable else 0
    if blocking and pct == 100:
        pct = 99
    stage = ("development_incomplete" if any(i["status"] in ("failed", "not_tested") and i["critical"] for i in flat)
             else "ready_for_controlled_verification" if not blocking else "development_complete_owner_actions_pending")
    return {"categories": cats, "evaluated_at": utcnow(), "test_files": ev["files"], "next": next_steps(flat),
            "summary": {"passed": len(passed), "applicable": len(applicable), "percent": pct, "blocking": len(blocking), "stage": stage,
                        "commercially_validated": False},
            "risks": [{"key": i["key"], "text": i["risk"]} for i in flat if i["risk"]]}
