from __future__ import annotations

import unittest
from unittest.mock import patch

from app.agent_service import RobotAgentService


class AgentEnvironmentTest(unittest.TestCase):
    def test_deepseek_environment_is_loaded_for_default_provider(self) -> None:
        with (
            patch.dict(
                "os.environ",
                {
                    "XLINE_AGENT_PROVIDER": "deepseek",
                    "DEEPSEEK_API_KEY": "test-deepseek-key",
                    "DEEPSEEK_MODEL": "deepseek-chat",
                },
                clear=False,
            ),
            patch.object(RobotAgentService, "_load_config"),
            patch.object(RobotAgentService, "_restore_pending_actions"),
        ):
            service = RobotAgentService()

        self.assertEqual(service.mode, "deepseek")
        self.assertEqual(service.model, "deepseek-chat")
        self.assertEqual(service.api_key, "test-deepseek-key")
        self.assertTrue(service.configured)


def test_unrelated_business_json_with_questions_is_not_rewritten() -> None:
    import json

    payload = {
        "ok": True,
        "kind": "quiz",
        "questions": ["第一题：选择一个答案", "第二题：选择一个答案"],
    }
    assert RobotAgentService._humanize_clarification_payload(
        json.dumps(payload, ensure_ascii=False)
    ) is None


def test_unrelated_json_with_next_question_but_no_clarification_marker_is_untouched() -> None:
    import json

    payload = {"kind": "faq", "next_question": "下一步是什么？"}
    assert RobotAgentService._humanize_clarification_payload(
        json.dumps(payload, ensure_ascii=False)
    ) is None


if __name__ == "__main__":
    unittest.main()

    def test_raw_clarification_tool_payload_is_not_shown_as_an_answer(self) -> None:
        import json

        payload = {
            "ok": True,
            "shape": "corridor",
            "dimensions": {"width_m": 12.0, "height_m": 2.0},
            "missing": ["layout_scope"],
            "next_question": "这更像设备布置描述。请确认要生成 CAD 平面图，还是只需要布局建议。",
            "next_question_key": "layout_scope",
        }
        clarification = RobotAgentService._humanize_clarification_payload(
            json.dumps(payload, ensure_ascii=False)
        )

        assert clarification is not None
        assert clarification["question"] == payload["next_question"]
        assert clarification["question_key"] == "layout_scope"


    def test_plain_user_facing_message_is_left_untouched(self) -> None:
        assert RobotAgentService._humanize_clarification_payload("请提供直径。") is None


    def test_tool_questions_list_is_humanized_without_invented_dimensions(self) -> None:
        import json

        payload = {
            "ok": True,
            "shape": "corridor",
            "dimensions": {"width_m": 12.0, "height_m": 2.0},
            "missing": ["layout_scope"],
            "questions": ["要生成可交付的 CAD 平面图，还是只需要布局建议？",
                          "如果生成图纸，请给出通道的实际宽度和长度。"],
        }
        clarification = RobotAgentService._humanize_clarification_payload(
            json.dumps(payload, ensure_ascii=False)
        )

        assert clarification is not None
        assert "12" not in clarification["question"]
        assert "CAD 平面图" in clarification["question"]
        assert clarification["question_key"] == "shape"
