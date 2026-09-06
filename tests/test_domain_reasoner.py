"""Unit tests for Universal Multi-Domain Reasoner (Medical, Automotive, Safety, General)."""

import pytest
from backend.services.domain_reasoner import domain_reasoner
from backend.mcp.tools import execute_mcp_tool


def test_medical_domain_symptom_reasoning():
    res = domain_reasoner.reason_query("כואב לי מאוד בשורש כף היד כבר שבוע")
    assert res.domain == "medical"
    assert any("כף יד" in e for e in res.detected_entities)
    assert "תור" in res.recommended_question or "אורתופד" in res.recommended_question


def test_medical_domain_eye_symptom():
    res = domain_reasoner.reason_query("שורפות לי העיניים ויש לי טשטוש בראייה")
    assert res.domain == "medical"
    assert any("עיניים" in e for e in res.detected_entities)


def test_automotive_domain_brake_problem():
    res = domain_reasoner.reason_query("יש לי חריקות מתכת חזקות כשאני לוחץ על הבלם ברכב")
    assert res.domain == "automotive"
    assert any("רפידות" in e or "בלם" in e or "צלחות" in e for e in res.detected_entities)
    assert "יצרן" in res.recommended_question or "דגם" in res.recommended_question


def test_automotive_domain_engine_overheating():
    res = domain_reasoner.reason_query("הרכב מתחמם בפקקים ויש חום מנוע גבוה")
    assert res.domain == "automotive"
    assert any("רדיאטור" in e or "תרמוסטט" in e or "קירור" in e for e in res.detected_entities)


def test_safety_hazard_electrical():
    res = domain_reasoner.reason_query("עבודה עם חשמל חי ולוחות מתח גבוה")
    assert res.domain == "safety"
    assert any("דיאלקטרי" in e or "מבודד" in e or "1000V" in e for e in res.detected_entities)


def test_mcp_guided_finder_multi_domain():
    # 1. Medical MCP
    med_mcp = execute_mcp_tool("holycow_guided_finder", {
        "part_or_category": "כאבי גב ופריצת דיסק",
        "latest_user_utterance": "אני צריך לדעת לאיזה רופא מומחה לפנות"
    })
    assert med_mcp["domain"] == "medical"
    assert any("עמוד שדרה" in e or "גב" in e or "אורתופד" in e for e in med_mcp["detected_entities"])

    # 2. Automotive MCP
    auto_mcp = execute_mcp_tool("holycow_guided_finder", {
        "part_or_category": "הרכב לא מניע בבוקר",
        "latest_user_utterance": "שומעים תקתוקים והסטרטר לא מסתובב"
    })
    assert auto_mcp["domain"] == "automotive"
    assert any("מצבר" in e or "סטרטר" in e or "מתנע" in e for e in auto_mcp["detected_entities"])
