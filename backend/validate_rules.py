# -*- coding: utf-8 -*-
"""Empirically validate plan_week() against the documented Sous Chef rules.
Stubs langchain so we can import the REAL plan_week from agent/graph.py."""
import sys, types
from unittest.mock import MagicMock

# --- Stub external modules so graph.py imports cleanly ---
for name in ["langchain_groq", "langchain_core", "langchain_core.messages", "httpx"]:
    sys.modules[name] = types.ModuleType(name)
sys.modules["httpx"].AsyncClient = MagicMock()
sys.modules["langchain_groq"].ChatGroq = MagicMock()
for cls in ["HumanMessage", "SystemMessage", "AIMessage", "ToolMessage"]:
    setattr(sys.modules["langchain_core.messages"], cls, MagicMock())

import os
os.environ.setdefault("GROQ_API_KEY", "x")
os.environ.setdefault("SUPABASE_URL", "http://x")
os.environ.setdefault("SUPABASE_SERVICE_KEY", "x")

from agent.graph import plan_week, GRAVIES, SABZIS, DAL_GRAVIES, is_monsoon

DAL_RICE = {"dal", "kadhi", "sambar", "santula", "rajma", "black chana"}
PANEER_GRAVIES = {"matar paneer", "palak paneer", "paneer handi"}
VEG_PARATHA = {"chole", "matar paneer", "palak paneer", "chana masala", "aloo gobi gravy", "paneer handi"}

violations = {}
def rec(rule, detail):
    violations.setdefault(rule, []).append(detail)

N = 3000
for _ in range(N):
    wk = plan_week(history=[])
    gravies_seen, sabzis_seen = [], []
    for d in wk:
        dt = d["day_type"]
        g = d.get("gravy", "")
        s = d.get("sabzi", "")
        meal = d["lunch"].lower()
        day = d["day"]

        # R1: no gravy repeat in week (skip khichdi days w/o gravy)
        if g:
            if g in gravies_seen:
                rec("R1 gravy repeat in week", f"{g}")
            gravies_seen.append(g)
        # R2: no sabzi repeat in week
        if s:
            if s in sabzis_seen:
                rec("R2 sabzi repeat in week", f"{s}")
            sabzis_seen.append(s)
        # R3: kadhi ONLY with fish
        if "kadhi" in g and dt != "fish":
            rec("R3 kadhi not on fish day", f"{day}:{dt}:{g}")
        # R4: rajma / black chana never with meat
        if ("rajma" in g or "black chana" in g) and dt in ("chicken", "fish"):
            rec("R4 rajma/chana with meat", f"{day}:{dt}:{g}")
        # R5: torai must be sabzi, never gravy
        if "torai" in g:
            rec("R5 torai as gravy", g)
        # R6: fish day -> rice
        if dt == "fish" and "rice" not in meal:
            rec("R6 fish day not rice", f"{day}:{meal}")
        # R7: NO roti/paratha + dal combo
        if any(x in g for x in ["dal", "kadhi", "sambar"]) and ("paratha" in meal or "roti" in meal):
            rec("R7 dal+paratha/roti combo", f"{day}:{g}:{meal}")
        # R8: chicken weekday (not Sat) -> parathas/rotis unless dal-gravy->rice
        if dt == "chicken" and day != "Saturday":
            if g in DAL_GRAVIES and "rice" not in meal:
                rec("R8 chicken dal-gravy not rice", f"{day}:{g}:{meal}")
        # R9: Saturday chicken -> stuffed paratha OR khichdi
        if day == "Saturday" and dt in ("chicken",) and "stuffed paratha" not in meal:
            rec("R9 saturday not stuffed paratha", meal)
        # R10: veg+paneer gravy should NOT also add paneer bhurji
        if dt == "veg" and g in PANEER_GRAVIES and "paneer bhurji" in meal:
            rec("R10 paneer gravy + paneer bhurji", f"{g}:{meal}")
        # R11: veg day, non-paneer gravy -> should have paneer bhurji side
        if dt == "veg" and g and g not in PANEER_GRAVIES and "paneer bhurji" not in meal and "chicken curry" not in g:
            rec("R11 veg no-paneer missing bhurji", f"{g}:{meal}")

    # R12: weekly rotation Mon/Wed/Sat chicken, Thu veg
    by_day = {d["day"]: d["day_type"] for d in wk}
    for fixed_day, must in [("Monday","chicken"),("Wednesday","chicken"),("Thursday","veg")]:
        if by_day.get(fixed_day) not in (must, "khichdi"):
            rec(f"R12 {fixed_day} not {must}", by_day.get(fixed_day))

print(f"Ran {N} weeks. is_monsoon={is_monsoon}\n")
if not violations:
    print("ALL RULES PASSED - no violations found.")
else:
    for rule in sorted(violations):
        v = violations[rule]
        examples = list(dict.fromkeys(v))[:5]
        print(f"[FAIL] {rule}: {len(v)} hits. e.g. {examples}")
