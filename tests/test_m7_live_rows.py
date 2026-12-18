"""Replay fragments taken from the recorded M7 live diplomacy runs."""
from __future__ import annotations

from unittest import TestCase
from unittest.mock import patch

from bridge import m7_diplomacy_controls as m7


class Bridge:
    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = []

    def run(self, script, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append({
            "script": script,
            "guard": guard,
            "delay": delay,
            "timeout": timeout,
            **kwargs,
        })
        return list(self.rows)


# Replay fragment from 07_wargoal_round2_read.json, whose real
# play_goals/goals_after results contain these two conquest goals.  That
# report has no m7g_* AS_ROW excerpt, so these lines are reconstructed from
# the recorded parsed fields, including the exact raw names, rather than
# claimed as copied log lines.
PLAY_GOAL_ROWS = [
    "m7g_count|5|40|1839年1月1日|dw_586169790,4A8xBq4DAAA=|target_primary|0",
    "m7g_count|5|40|1839年1月1日|dw_586169790,4A8xBq4DAAA=|initiator_primary|1",
    "m7g_count|5|40|1839年1月1日|dw_586169790,4A8xBq4DAAA=|target_secondary|0",
    "m7g_count|5|40|1839年1月1日|dw_586169790,4A8xBq4DAAA=|initiator_secondary|0",
    (
        "m7g_goal|initiator_primary|5|40|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|5|FRA|征服地区|"
        "征服\x16ANH40!\x16flag_overlay!\x15tooltippable_name \x15"
        "tooltip:dw_1919667357,EwQAAA==,EMPTY_STRING,StateTooltip "
        "安哈尔特\x15!\x15!|0"
    ),
    (
        "m7g_goal_target|initiator_primary|5|40|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|40|ANH"
    ),
    (
        "m7g_goal_target_state|initiator_primary|5|40|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|1043"
    ),
    "m7g_count|6|44|1839年1月1日|dw_586169790,4A8xBq4DAAA=|target_primary|0",
    "m7g_count|6|44|1839年1月1日|dw_586169790,4A8xBq4DAAA=|initiator_primary|1",
    "m7g_count|6|44|1839年1月1日|dw_586169790,4A8xBq4DAAA=|target_secondary|0",
    "m7g_count|6|44|1839年1月1日|dw_586169790,4A8xBq4DAAA=|initiator_secondary|0",
    (
        "m7g_goal|initiator_primary|6|44|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|6|PRU|征服地区|"
        "征服\x16BRE44!\x16flag_overlay!\x15tooltippable_name \x15"
        "tooltip:dw_1919667357,yQEAAA==,EMPTY_STRING,StateTooltip "
        "不来梅\x15!\x15!|0"
    ),
    (
        "m7g_goal_target|initiator_primary|6|44|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|44|BRE"
    ),
    (
        "m7g_goal_target_state|initiator_primary|6|44|1839年1月1日|"
        "dw_586169790,4A8xBq4DAAA=|0|457"
    ),
]

# 14_treaty_open_probe_read.json recorded the successful NET/wood offer with
# min=10, max=1226, quantity_milli=306000 and these 35 live goods options.
# The only raw m7tg_after AS_ROW in the reports is the failed7 furniture run,
# so this AS_ROW-shaped replay fragment is reconstructed from the recorded
# successful fields and the confirmed row layout.
TREATY_GOODS = [
    ("wood", "木材"),
    ("tools", "工具"),
    ("furniture", "家具"),
    ("merchant_marine", "商船"),
    ("coffee", "咖啡"),
    ("engines", "发动机"),
    ("groceries", "加工食品"),
    ("silk", "丝绸"),
    ("clothes", "衣物"),
    ("clippers", "帆船"),
    ("dye", "染料"),
    ("luxury_furniture", "高档家具"),
    ("luxury_clothes", "高档衣物"),
    ("fish", "鱼类"),
    ("opium", "鸦片"),
    ("copper", "铜"),
    ("wine", "葡萄酒"),
    ("tea", "茶叶"),
    ("fruit", "水果"),
    ("fine_art", "艺术品"),
    ("meat", "肉类"),
    ("iron", "铁"),
    ("fabric", "织物"),
    ("paper", "纸张"),
    ("sugar", "糖"),
    ("hardwood", "硬木"),
    ("porcelain", "瓷器"),
    ("glass", "玻璃"),
    ("coal", "煤炭"),
    ("tobacco", "烟草"),
    ("liquor", "烈酒"),
    ("grain", "谷物"),
    ("artillery", "火炮"),
    ("oil", "油"),
    ("small_arms", "轻武器"),
]

TREATY_GOODS_RANGE_ROWS = [
    "m7tp_added|1",
    "m7tg_picked|1",
    "m7tg_count|1",
    (
        "m7tg_base|dw_3957840494,IJpHdK4DAAA=|商品输送|"
        "0100000100|10|10|0|0|1|1|30"
    ),
    f"m7tg_goods_count|{len(TREATY_GOODS)}",
    *[f"m7tg_goods|{key}|{name}" for key, name in TREATY_GOODS],
    (
        "m7tg_after|dw_3957840494,IJpHdK4DAAA=|商品输送|"
        "0100000100|10|1226|306000|1|1|1|30"
    ),
    "m7tg_after_goods|wood",
]


class LiveRowReplayTest(TestCase):
    def test_play_goals_reads_existing_fra_and_pru_conquest_goals(self):
        bridge = Bridge(PLAY_GOAL_ROWS)

        goals = m7._read_play_goals(bridge, "FRA", 1839, 1)

        by_holder = {goal["holder_tag"]: goal for goal in goals}
        self.assertEqual({"FRA", "PRU"}, set(by_holder))
        self.assertEqual("1043", by_holder["FRA"]["target_state_id"])
        self.assertEqual("457", by_holder["PRU"]["target_state_id"])
        self.assertEqual(
            "221ca4b3c5d4789140814fb1b4a663fb",
            by_holder["FRA"]["fingerprint"],
        )
        self.assertEqual(
            "3002fbebe5b77520defe140556807018",
            by_holder["PRU"]["fingerprint"],
        )

        unchanged = m7._read_play_goals(bridge, "FRA", 1839, 1)
        self.assertEqual(
            [],
            m7._new_rows_delta(
                goals, unchanged, lambda row: row["semantic_fingerprint"]
            ),
        )

    def test_treaty_goods_range_reads_net_wood_quantity_range(self):
        bridge = Bridge(TREATY_GOODS_RANGE_ROWS)

        with patch.object(m7, "_panels", return_value={}):
            info = m7._read_treaty_goods_range(
                bridge,
                "GBR",
                1839,
                1,
                "30",
                "NET",
                "offer",
                "dw_3957840494,IJpHdK4DAAA=",
                "wood",
                "木材",
            )

        self.assertIsNotNone(info)
        self.assertEqual("wood", info["goods_key"])
        self.assertEqual([{"key": "wood", "name": "木材"}], info["goods"])
        self.assertEqual(10, info["min_quantity"])
        self.assertEqual(1226, info["max_quantity"])
        self.assertEqual(306000, info["quantity_milli"])
        self.assertEqual(("1", "30"), (info["first_id"], info["second_id"]))
        self.assertTrue(info["complete"])
        self.assertTrue(info["possible"])
