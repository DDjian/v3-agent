"""One cabinet per call. The caller owns dispatch, adjudication and persistence."""
from pathlib import Path
import re

from . import responses
from .briefing import decision_view
from .memory import cabinet_memory

_PROFILES = Path(__file__).with_name("profiles")
_TAG_RE = re.compile(r"^[A-Z0-9]{2,4}$")
_SPECIAL = {
    "event_only": "月中事件专会。沿用国策，只选这个事件的一个合法选项，不能改动已下发的月令。",
    "treaty_only": (
        "外交来函专会。month_start 是月初本国资料，letter 是当天条款。influence_cost 是每期影响力占用，"
        "余量不足可能导致赤字。recipient_market 是收件国市场价和买卖单。quantity 是每周单位数，"
        "估算的货值不能直接当作财政净支出。检查条款方向、期限、投资权能否使用及海外风险。"
        "只选一个编号，accept 接受，decline 拒绝。不可修改月令、自行追加条件或假定已经生效。"
    ),
}
_ARCHIVE = ("cabinet_archive 只含本国历史。benchmarks 是历史指标，political_changes 是面板变化，"
            "last_month.in_chosen_order 与上月 chosen 同序。待核不能视为已生效或失败。")


def _ask(payload, instructions, check):
    """Retry only malformed model answers. No game action is executed here."""
    correction = ""
    for attempt in range(3):
        try:
            return check(responses.request(payload, instructions + correction))
        except ValueError as exc:
            if attempt == 2:
                raise
            correction = "\n上次答复未通过检查。请纠正。" + str(exc)


def _profile_text(tag):
    if not isinstance(tag, str) or not _TAG_RE.fullmatch(tag):
        raise ValueError("unknown seat")
    path = _PROFILES / f"{tag}.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return f"你代表 {tag} 的独立内阁，依据本国简报、公开情报与本国历史独立施政，口吻与战略符合本国国情。"


def _reply(reply, visible, own):
    if not isinstance(reply, dict) or "picks" not in reply:
        raise ValueError("请提供含 picks 的 JSON 对象")
    normalized = {}
    for key in ("line", "why", "watch", "strategy"):
        val = reply.get(key, "")
        normalized[key] = val.strip() if isinstance(val, str) else str(val).strip()
    picks = reply["picks"]
    if not isinstance(picks, list) or any(type(i) is not int or str(i) not in visible for i in picks):
        raise ValueError("只选本次可见的整数编号")
    non_build = [i for i in picks if visible[str(i)][0] != "build"]
    if len(non_build) != len(set(non_build)):
        raise ValueError("非建造动作不能重复选择同一编号")
    if own.get("mode") in _SPECIAL and len(picks) != 1:
        raise ValueError("专会只能选一项")
    chosen = [visible[str(i)] for i in picks]
    events = {action[1] for action in visible.values() if action[0] == "event"}
    events.update(e["id"] for e in own.get("events", ()) if e.get("due"))
    answered = [action[1] for action in chosen if action[0] in ("event", "allow_expiry")]
    if events.difference(answered) or len(answered) != len(set(answered)):
        raise ValueError("请逐一处理有选项或即将到期的事件，每个事件仅选一项")
    return {**reply, **normalized, "chosen": chosen}


def decide(packet, history=(), *, provider="responses"):
    """Convert one Seat.packet() plus completed months of this seat into a proposed ballot."""
    if provider != "responses":
        raise ValueError("仅支持 responses")
    memory, archive = cabinet_memory(packet, history)
    tag, own = packet["seat"], packet["own"]
    mode = own.get("mode")
    profile = _profile_text(tag)
    payload = decision_view(packet, memory, plan=None)
    rules = (_PROFILES / "mandate.md").read_text(encoding="utf-8") + "\n" + profile
    if archive:
        payload["cabinet_archive"] = archive
        rules += "\n" + _ARCHIVE
    if mode in _SPECIAL:
        rules += "\n" + _SPECIAL[mode]
    visible = payload["brief"]["actions"]
    if mode in _SPECIAL and not visible:
        raise ValueError("专会缺少可用选项")
    reply = _ask(payload, rules, lambda answer: _reply(answer, visible, own))
    return {"seat": tag, "date": packet["date"], "provided_ids": list(map(int, visible)),
            "topics": [mode] if mode in _SPECIAL else ["all"], "plan": None, **reply}
