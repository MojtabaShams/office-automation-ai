from __future__ import annotations

from types import SimpleNamespace

from langchain_core.messages import HumanMessage


def test_core_processes_and_forms_are_seeded_and_published(client) -> None:
    from app.agents.guidance import match_process
    from app.core.database import SessionLocal
    from app.models.role import Role
    from app.services import form_service, process_flow_service
    from app.services import process_service

    with SessionLocal() as db:
        process_ids = {
            process["id"] for process in process_flow_service.published_processes(db)
        }
        form_ids = {
            form["form_id"] for form in form_service.list_forms(db, active_only=True)
        }
        role_ids = {role.id for role in db.query(Role).all()}
        stage_role_ids = {
            stage["assignee"]["accessLevelId"]
            for process_id in process_ids
            if process_id
            in {
                "process-leave",
                "process-complaint",
                "process-suggestion-feedback",
                "process-construction-permit",
            }
            for stage in (
                process_service.get_definition(db, process_id).published_json.get("stages", [])
            )
            if stage.get("assignee", {}).get("kind") == "role"
        }
        natural_language_matches = {
            "leave": match_process(
                db, "می‌خواهم از ۲۰ آذر تا ۳۰ آذر مرخصی استحقاقی بگیرم"
            ),
            "complaint": match_process(db, "می‌خواهم شکایت ثبت کنم"),
            "feedback": match_process(db, "پیشنهادات و انتقادات"),
            "construction": match_process(db, "پروانه ساختمانی می‌خواهم"),
        }

    assert {
        "process-leave",
        "process-complaint",
        "process-suggestion-feedback",
        "process-construction-permit",
    } <= process_ids
    assert {
        "leave_request",
        "complaint",
        "suggestion_feedback",
        "construction_permit",
    } <= form_ids
    assert stage_role_ids <= role_ids
    assert natural_language_matches == {
        "leave": "process-leave",
        "complaint": "process-complaint",
        "feedback": "process-suggestion-feedback",
        "construction": "process-construction-permit",
    }


def test_intent_router_separates_missing_process_from_access_denial(monkeypatch) -> None:
    from app.agents import nodes

    user = SimpleNamespace(id="user-1", role_id="role-applicant", role="applicant")

    class FakeDb:
        def get(self, _model, _user_id):
            return user

    db = FakeDb()
    state = {
        "user_id": user.id,
        "messages": [HumanMessage(content="می‌خواهم مرخصی استحقاقی بگیرم")],
    }
    config = {"configurable": {"db": db}}

    monkeypatch.setattr(nodes.guidance, "match_process", lambda *_args: None)
    missing = nodes.intent_router(state, config)
    assert missing["intent"] == "process_not_found"

    row = SimpleNamespace(
        published_json={
            "stages": [
                {"assignee": {"kind": "role", "accessLevelId": "role-employee"}}
            ]
        }
    )
    monkeypatch.setattr(nodes.guidance, "match_process", lambda *_args: "process-leave")
    monkeypatch.setattr(nodes.process_service, "get_definition", lambda *_args: row)
    monkeypatch.setattr(nodes.process_access_service, "can_view_process", lambda *_args: False)

    denied = nodes.intent_router(state, config)
    assert denied == {
        "intent": "process_forbidden",
        "pending_process_id": "process-leave",
    }


def test_no_process_reply_does_not_blame_user_permissions(monkeypatch) -> None:
    from app.agents import nodes

    monkeypatch.setattr(nodes.process_flow_service, "published_processes", lambda _db: [])
    result = nodes.advisor(
        {
            "intent": "process_not_found",
            "messages": [HumanMessage(content="درخواست مرخصی")],
        },
        {"configurable": {"db": None}},
    )

    reply = result["messages"][0].content
    assert "هیچ فرایند منتشرشده‌ای" in reply
    assert "سطح دسترسی شما مربوط نیست" in reply


def test_process_catalog_does_not_call_role_filtering_global_absence(monkeypatch) -> None:
    from app.services import consultation_service, process_access_service

    monkeypatch.setattr(
        consultation_service,
        "list_published",
        lambda _db: [{"id": "process-leave", "stages": []}],
    )
    monkeypatch.setattr(process_access_service, "can_view_process", lambda *_args: False)

    assert "برای نقش کاربری شما قابل مشاهده نیست" in consultation_service.list_text(
        object(), user=object()
    )
