"""Assistant planning mutations must pass through exact, single-use approval."""

from datetime import datetime, timezone

from server.api import create_app
from server.dashboard import DashboardSettings
from server.storage import Store
from server.tools import Toolbox
from core.goals import ActionDraft, Goals


def test_agent_action_status_requires_approval(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    toolbox = Toolbox(store)
    create_app(
        toolbox=toolbox, dashboard=DashboardSettings(tmp_path, b"1" * 20), cloud_enabled=False
    )
    goals = Goals(store)
    identifier = goals.create_action(
        "local", ActionDraft(title="Review proposal"), datetime.now(timezone.utc)
    )

    proposal = toolbox.invoke(
        "local", "planning_action_status", {"id": identifier, "status": "done"}
    )
    assert "Mark plan action" in proposal["summary"]
    assert goals.actions()[0].status == "open"
    assert toolbox.decide("local", proposal["id"], False) == "Action declined."
    assert goals.actions()[0].status == "open"

    proposal = toolbox.invoke(
        "local", "planning_action_status", {"id": identifier, "status": "done"}
    )
    assert "Updated plan action" in toolbox.decide("local", proposal["id"], True)
    assert goals.actions()[0].status == "done"


def test_agent_action_create_requires_approval(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    toolbox = Toolbox(store)
    create_app(
        toolbox=toolbox, dashboard=DashboardSettings(tmp_path, b"1" * 20), cloud_enabled=False
    )
    proposal = toolbox.invoke(
        "local", "planning_action_create", {"title": "Call advisor", "minutes": 20}
    )
    assert "Create plan action" in proposal["summary"]
    assert Goals(store).actions() == []
    toolbox.decide("local", proposal["id"], True)
    assert Goals(store).actions()[0].title == "Call advisor"


def test_agent_action_edit_requires_approval(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    toolbox = Toolbox(store)
    create_app(
        toolbox=toolbox, dashboard=DashboardSettings(tmp_path, b"1" * 20), cloud_enabled=False
    )
    goals = Goals(store)
    identifier = goals.create_action(
        "local", ActionDraft(title="Draft note"), datetime.now(timezone.utc)
    )

    proposal = toolbox.invoke(
        "local",
        "planning_action_edit",
        {
            "id": identifier,
            "title": "Draft proposal",
            "minutes": 45,
        },
    )
    assert "Draft proposal" in proposal["summary"]
    assert goals.actions()[0].title == "Draft note"
    toolbox.decide("local", proposal["id"], True)
    assert (goals.actions()[0].title, goals.actions()[0].minutes) == ("Draft proposal", 45)
