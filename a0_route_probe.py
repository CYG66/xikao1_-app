"""Read-only deterministic route probe for A0 audit. No model network calls."""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

root = Path(__file__).parent / "backend"
sys.path.insert(0, str(root))
os.environ.setdefault("XLINE_AGENT_DISABLE_SCHEDULER", "1")
# Keep all runtime state away from real user data.
os.environ["XLINE_TEST_ISOLATION_ROOT"] = str(Path(__file__).parent / ".a0_route_isolation")
os.environ["XLINE_INTEGRATION_PROFILE"] = "0"

from app.agent_service import RobotAgentService  # noqa: E402

svc = RobotAgentService(restore_pending_actions=False)
svc.mode = "local"
svc.api_keys = {}

cases = [
    ("new_dimension_circle", "新建一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米"),
    ("draw_dimension_circle", "请画一个直径20毫米的圆，圆心在(0,0)，坐标单位为毫米"),
    ("rectangle_multi", "画一个宽80米高50米的矩形，四角各有一个半径2米的圆"),
    ("heart_outline", "绘画一个爱心轮廓，宽度5米，高度5米"),
    ("spiral_text", "生成一条线，从原点出发旋转三圈，半径逐渐增大"),
    ("radial_circles", "以原点为中心，画8个半径5毫米的圆，均匀分布"),
    ("selected_translate", "把选中的图形向右移动2毫米"),
    ("chain_rotate_copy", "把刚才的矩形旋转30度，然后复制到右边"),
    ("tangent_add", "在现有蓝图上增加一个与左边圆相切的圆"),
    ("mirror_edit", "修改这个图形，让它和另一个图形关于中线对称"),
    ("geometry_then_robot", "画一个直径3米的圆，画完后让小车沿着轮廓走一圈"),
    ("robot_circle", "让小车走一个直径3米的圆"),
    ("parking_add", "画一个停车位，长5米宽2.5米，再在旁边加一个同样的"),
    ("query_export", "查询当前图纸的版本并导出DXF"),
    ("basketball_scale", "把篮球场整体放大1.2倍"),
    ("delete_second", "删除第2个图形"),
    ("center_radius", "把中心圆半径改成1.8米"),
    ("gear_special", "生成一个齿轮，8个齿，齿根圆直径20毫米"),
    ("stair_special", "画一个楼梯，宽1.2米，10级"),
    ("heart_lightbox", "设计一个心形灯箱，宽2米高2米"),
    ("free_curve", "不用模板，随便画个闭合曲线，最大宽5米"),
    ("add_without_new", "在图上加一个圆，但不要新建图纸"),
    ("regenerate_history", "重新生成刚才那个图，尺寸不变"),
    ("trim_unsupported", "把选中的线段裁剪掉超出外框的部分"),
    ("compound_no_clarify", "画两个并排的圆，直径都是20毫米，宽度改成100毫米"),
    ("move_phrase", "把图形挪一下，往左一点"),
    ("vague_shape", "画个好看的东西"),
]

rows = []
for case_id, message in cases:
    try:
        rules = svc.route_intent(message, mode="advanced")
        resolved = svc.resolve_intent(message, mode="advanced", history=[])
        rows.append({
            "case_id": case_id, "message": message,
            "rules": {k: rules.get(k) for k in (
                "name", "operation", "decision_source", "confidence", "tool_family"
            )},
            "resolved": {k: resolved.get(k) for k in (
                "name", "operation", "decision_source", "confidence",
                "clarification_required", "clarification_question", "review_required"
            )},
            "review": resolved.get("review"),
        })
    except Exception as exc:
        rows.append({"case_id": case_id, "message": message, "error": f"{type(exc).__name__}: {exc}"})

out = Path(__file__).parent / "a0_route_probe.json"
out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
for row in rows:
    if "error" in row:
        print(f"{row['case_id']}: ERROR {row['error']}")
    else:
        r = row["resolved"]
        print(f"{row['case_id']}: {r['name']}/{r['operation']} src={r['decision_source']} clar={r['clarification_required']} q={r.get('clarification_question')}")
