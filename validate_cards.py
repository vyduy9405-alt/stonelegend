#!/usr/bin/env python3
"""
焰霜战记 - 卡牌校验脚本
读取 cards.json，按基准线 `费 = 攻 + 血 - 1` 核对每张随从/武器的身材偏离，
并校验设计约束（亡语数量、每职业嘲讽数、关键字合法性等）。

用法:
    python3 validate_cards.py [path/to/cards.json]
退出码: 0 = 全部通过; 1 = 存在错误(ERROR)
"""
import json
import sys
from collections import defaultdict

# ── 身材溢价政策 (premium = 攻+血 - (费+1)) ──────────────────────────
# 公式 `费=攻+血-1` 视为「地板线」。在其上为不同卡类定义合理溢价带:
#   · 白板随从(无机制)          : 允许 0 ~ +2 (无效果补偿)
#   · 防御机制(嘲讽/圣盾)        : 允许 0 ~ +3 (防御身材 tempo 价值低)
#   · 一般效果(战吼/亡语/冻结等)  : 允许 0 ~ +2
#   · 武器                        : 允许 0 ~ +2
#   · 传说                        : 豁免(单独标注，不告警)
# 低于 -2 一律「偏弱」。超过对应上限 -> 「偏强」需复审。详见 BALANCE.md
WARN_LOW = -2
DEFENSIVE_KW = {"taunt", "divineShield"}


def premium_ceiling(card):
    kws = set(card.get("keywords", []))
    if kws & DEFENSIVE_KW:
        return 3
    return 2  # 白板 / 一般效果 / 武器 统一 +2 上限

KNOWN_KEYWORDS = {
    "battlecry", "deathrattle", "taunt", "charge", "divineShield", "freeze",
    "chain", "combo", "weather", "armor", "draw", "heal", "aoe", "summon",
    "endOfTurn",
}
VALID_TYPES = {"minion", "spell", "weapon"}
VALID_RARITY = {"common", "rare", "epic", "legendary"}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check_card(c, errors, warnings):
    cid = c.get("id", "?")
    name = c.get("name", "?")
    tag = f"[{cid}] {name}"

    # --- 字段合法性 ---
    if c.get("type") not in VALID_TYPES:
        errors.append(f"{tag}: 非法 type={c.get('type')}")
    if c.get("rarity") not in VALID_RARITY:
        errors.append(f"{tag}: 非法 rarity={c.get('rarity')}")
    for kw in c.get("keywords", []):
        if kw not in KNOWN_KEYWORDS:
            warnings.append(f"{tag}: 未知关键字 '{kw}'")

    # --- 身材基准线校验 (随从/武器有攻血) ---
    if c["type"] in ("minion", "weapon"):
        atk, hp, cost = c.get("attack"), c.get("health"), c.get("cost")
        if atk is None or hp is None:
            errors.append(f"{tag}: {c['type']} 缺少 attack/health")
            return None
        expected_sum = cost + 1            # 基准线: 攻+血 = 费+1
        premium = (atk + hp) - expected_sum  # >0 强于白板, <0 弱于白板
        is_legendary = c.get("rarity") == "legendary"
        ceiling = premium_ceiling(c)
        flag = "OK"
        if is_legendary:
            flag = "传说(豁免)"
        elif premium < WARN_LOW:
            flag = "⚠ 偏弱"
            warnings.append(f"{tag}: 身材偏弱 premium={premium:+d} (上限 ≤{ceiling}) ({atk}/{hp} @ {cost}费)")
        elif premium > ceiling:
            flag = f"⚠ 偏强(>{ceiling})"
            warnings.append(f"{tag}: 身材偏强 premium={premium:+d} 超上限+{ceiling} ({atk}/{hp} @ {cost}费)")
        return (cid, name, cost, f"{atk}/{hp}", premium, flag)
    else:
        # 法术不应带攻血
        if c.get("attack") is not None or c.get("health") is not None:
            warnings.append(f"{tag}: 法术不应有 attack/health")
        return None


def check_constraints(cards, errors, warnings):
    by_faction = defaultdict(list)
    for c in cards:
        by_faction[c["faction"]].append(c)

    def has(c, kw):
        return kw in c.get("keywords", [])

    # 至少 3 张亡语随从
    dr = [c for c in cards if has(c, "deathrattle")]
    line = f"亡语随从: {len(dr)} 张 ({', '.join(c['name'] for c in dr)})"
    (errors if len(dr) < 3 else _ok).append(line) if len(dr) < 3 else print("  ✓ " + line)

    # 每职业至少 2 张嘲讽
    for fac in ("pyromancer", "frostWarden"):
        taunts = [c for c in by_faction[fac] if has(c, "taunt")]
        line = f"{fac} 嘲讽: {len(taunts)} 张 ({', '.join(c['name'] for c in taunts)})"
        if len(taunts) < 2:
            errors.append(line)
        else:
            print("  ✓ " + line)

    # 每职业牌数应为 15 (传说为新增, 单独提示)
    for fac in ("pyromancer", "frostWarden"):
        cnt = len(by_faction[fac])
        print(f"  · {fac} 共 {cnt} 张")
    print(f"  · neutral 共 {len(by_faction['neutral'])} 张")

    # ID 唯一性
    ids = [c["id"] for c in cards]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        errors.append(f"重复 ID: {sorted(dup)}")


_ok = []  # 占位


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "cards.json"
    data = load(path)
    cards = data["cards"]
    errors, warnings = [], []

    print(f"=== 《{data.get('game','?')}》卡牌校验  共 {len(cards)} 张 ===\n")
    print("【身材基准线】 premium = (攻+血) - (费+1)   0=贴线  +强  -弱")
    print(f"{'ID':<5}{'名称':<14}{'费':<4}{'攻/血':<7}{'premium':<9}{'判定'}")
    print("-" * 56)
    rows = []
    for c in cards:
        r = check_card(c, errors, warnings)
        if r:
            rows.append(r)
    for cid, name, cost, ab, premium, flag in rows:
        pad = 14 - sum(2 if ord(ch) > 127 else 1 for ch in name)
        print(f"{cid:<5}{name}{' ' * max(pad,1)}{cost:<4}{ab:<7}{premium:<+9d}{flag}")

    print("\n【设计约束校验】")
    check_constraints(cards, errors, warnings)

    print("\n【告警 WARNINGS】")
    print("\n".join("  ⚠ " + w for w in warnings) if warnings else "  (无)")

    print("\n【错误 ERRORS】")
    print("\n".join("  ✗ " + e for e in errors) if errors else "  (无)")

    print(f"\n结果: {'❌ 未通过' if errors else '✅ 通过'}  "
          f"(错误 {len(errors)} / 告警 {len(warnings)})")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
