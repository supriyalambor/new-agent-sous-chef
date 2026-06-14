# -*- coding: utf-8 -*-
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
import os, json, httpx, random
from datetime import datetime, timedelta

# ── LLM ──────────────────────────────────────────────────────────────────────
llm = ChatGroq(
    model="llama-3.1-8b-instant",
    groq_api_key=os.getenv("GROQ_API_KEY"),
    temperature=0.3,
    max_tokens=800,
)

def sb_headers():
    key = os.getenv("SUPABASE_SERVICE_KEY")
    return {"apikey": key, "Authorization": f"Bearer {key}",
            "Content-Type": "application/json", "Prefer": "return=representation"}

def sb_url(path):
    return f"{os.getenv('SUPABASE_URL')}/rest/v1/{path}"

# ── Meal data ─────────────────────────────────────────────────────────────────
GRAVIES = {
    "fish":    ["kadhi", "palak dal", "sambar", "moong dal", "lauki dal", "santula"],
    "chicken": ["dal tadka", "palak dal", "aloo gobi gravy", "moong dal", "lauki dal",
                "chole", "chicken xacuti"],
    "veg":     ["matar paneer", "rajma soyabean", "chole", "palak paneer", "chana masala",
                "paneer handi", "santula", "moong dal", "rajma", "black chana"],
}

DAL_GRAVIES = {"dal tadka", "palak dal", "moong dal", "lauki dal", "sambar", "kadhi",
               "santula", "rajma", "black chana", "rajma soyabean"}

SABZIS = ["torai", "bhindi fry", "beans carrot", "cauliflower matar aloo", "cabbage",
          "baingan bharta", "beetroot", "lauki", "parwal", "mix veg", "aloo shimla mirch",
          "methi", "aloo jeera", "sem sabzi", "tinda", "gawar", "aloo gobi dry"]

PROTEINS = {
    "chicken": ["chicken sukka", "chicken handi", "chicken masala", "pepper chicken"],
    "fish":    ["mackerel dry fry", "sardine dry fry", "mackerel rava fry", "sea bass fry"],
    "veg":     ["soyabean curry", "chana", "paneer"],
}

THU_PANEER_GRAVIES = ["matar paneer", "palak paneer", "paneer handi"]
GRAVY_CONTAINS_PROTEIN = {"matar paneer", "palak paneer", "paneer handi", "chicken curry",
                          "chicken xacuti"}
NEEDS_PANEER_BHURJI = {"chole", "aloo gobi gravy", "rajma soyabean", "rajma",
                        "black chana", "chana masala"}
GRAVY_SABZI_CONFLICTS = {
    "aloo gobi": ["aloo", "gobi"],
    "lauki dal": ["lauki"],
    "matar paneer": ["matar"],
    "palak dal": ["palak"],
}
VEG_PARATHA_GRAVIES = {"chole", "matar paneer", "palak paneer", "chana masala",
                        "aloo gobi gravy", "paneer handi"}
SAT_CHICKEN_GRAVIES = ["chole", "aloo gobi gravy", "chana masala"]

# Monsoon (Jun-Sep): Fri becomes Veg
MONSOON_MONTHS = {6, 7, 8, 9}
is_monsoon = datetime.now().month in MONSOON_MONTHS

# Mon=Chicken | Tue=Veg | Wed=Chicken | Thu=Veg | Fri=Fish/Veg | Sat=Chicken | Sun=Veg
DAY_TYPES = {
    0: "chicken", 1: "veg", 2: "chicken", 3: "veg",
    4: "veg" if is_monsoon else "fish",
    5: "chicken", 6: "veg"
}
DAY_LABELS = {"chicken": "Chicken", "fish": "Fish", "veg": "Veg",
              "khichdi": "Khichdi Special"}

# ── plan_week ─────────────────────────────────────────────────────────────────
def plan_week(history: list, avoid: list = None, replace: dict = None) -> list:
    avoid = [a.lower().strip() for a in (avoid or [])]
    replace = {k.lower().strip(): v.lower().strip() for k, v in (replace or {}).items()}

    # Extract history gravies/sabzis
    ALL_GRAVIES_LIST = (GRAVIES["chicken"] + GRAVIES["fish"] + GRAVIES["veg"] +
                        ["chicken curry"])
    MEAL_ALIASES = {"mix veggies": "mix veg", "mixed veg": "mix veg",
                    "mackerel fry": "mackerel dry fry", "sardine fry": "sardine dry fry",
                    "baingan": "baingan bharta"}
    used_gravies, used_sabzis = set(), set()
    for h in history:
        meal = h.get("meal", "").lower()
        for alias, canon in MEAL_ALIASES.items():
            meal = meal.replace(alias, canon)
        for g in ALL_GRAVIES_LIST:
            if g in meal: used_gravies.add(g)
        for s in SABZIS:
            if s in meal: used_sabzis.add(s)

    # Start from next Monday
    today = datetime.now()
    days_to_monday = (7 - today.weekday()) % 7
    monday = today if (days_to_monday == 0 and today.weekday() == 0) else today + timedelta(days=days_to_monday if days_to_monday > 0 else 7)

    week_plan = []
    used_week_gravies, used_week_sabzis, used_week_proteins = set(), set(), {}

    for i in range(7):
        date = monday + timedelta(days=i)
        day_type = DAY_TYPES[i]

        # ── Pick gravy ──
        if day_type == "chicken" and i == 5:  # Saturday
            sat_pool = [g for g in SAT_CHICKEN_GRAVIES
                        if g not in used_week_gravies and g not in used_gravies]
            if not sat_pool:
                sat_pool = ["__force_khichdi__"]
            allowed = sat_pool
        else:
            allowed = [replace.get(g, g) for g in GRAVIES[day_type]]
            allowed = [g for g in allowed if g not in avoid] or GRAVIES[day_type]

        gravy_pool = [g for g in allowed if g not in used_week_gravies and g not in used_gravies]
        if not gravy_pool:
            gravy_pool = [g for g in allowed if g not in used_gravies]
        if not gravy_pool:
            gravy_pool = [g for g in allowed if g not in used_week_gravies]
        if not gravy_pool:
            gravy_pool = allowed
        gravy = random.choice(gravy_pool)

        # ── Pick sabzi ──
        def sabzi_conflicts(g, s):
            for key, blocked in GRAVY_SABZI_CONFLICTS.items():
                if key in g.lower() and any(w in s.lower().split() for w in blocked):
                    return True
            return False

        sabzi_pool = [s for s in SABZIS if s not in used_week_sabzis
                      and s not in used_sabzis and not sabzi_conflicts(gravy, s)]
        if not sabzi_pool:
            sabzi_pool = [s for s in SABZIS if s not in used_week_sabzis
                          and not sabzi_conflicts(gravy, s)]
        if not sabzi_pool:
            sabzi_pool = [s for s in SABZIS if not sabzi_conflicts(gravy, s)] or SABZIS
        sabzi = random.choice(sabzi_pool)
        used_week_sabzis.add(sabzi)

        # ── Handle force khichdi ──
        if day_type == "chicken" and i == 5 and gravy == "__force_khichdi__":
            fish = random.choice(["Mackerel Dry Fry", "Sardine Dry Fry"])
            meal = f"Khichdi + Chokha + {fish}"
            week_plan.append({"date": date.strftime("%Y-%m-%d"), "day": date.strftime("%A"),
                               "day_type": "khichdi", "gravy": "khichdi", "sabzi": "none",
                               "protein": fish, "lunch": meal, "dinner": meal})
            continue

        # ── Saturday roll (before protein to avoid wasting slot) ──
        sat_roll = random.random() if (day_type == "chicken" and i == 5) else None
        if sat_roll is not None and sat_roll < 0.3:
            fish = random.choice(["Mackerel Dry Fry", "Sardine Dry Fry"])
            meal = f"Khichdi + Chokha + {fish}"
            week_plan.append({"date": date.strftime("%Y-%m-%d"), "day": date.strftime("%A"),
                               "day_type": "khichdi", "gravy": "khichdi", "sabzi": "none",
                               "protein": fish, "lunch": meal, "dinner": meal})
            continue

        # ── Pick protein ──
        if day_type == "veg" and gravy in THU_PANEER_GRAVIES:
            pool = [p for p in PROTEINS["veg"] if p != "paneer"
                    and p not in used_week_proteins.get("veg", set())]
            if not pool: pool = [p for p in PROTEINS["veg"] if p != "paneer"]
            protein = random.choice(pool) if pool else "paneer bhurji"
        else:
            pool = [p for p in PROTEINS[day_type]
                    if p not in used_week_proteins.get(day_type, set())]
            if not pool: pool = PROTEINS[day_type]
            protein = random.choice(pool)
        used_week_proteins.setdefault(day_type, set()).add(protein)

        # ── Starch ──
        if day_type == "chicken" and i == 5:  # Saturday
            can_use_curry = ("chicken curry" not in used_gravies
                             and "chicken curry" not in used_week_gravies)
            if sat_roll < 0.65 and can_use_curry:
                stuffing = random.choice(["Aloo", "Paneer Cauliflower", "Methi", "Palak"])
                starch = f"{stuffing} Stuffed Paratha"
                gravy = "chicken curry"
                protein = ""
            else:
                stuffing = random.choice(["Aloo", "Paneer Cauliflower", "Methi", "Palak"])
                starch = f"{stuffing} Stuffed Paratha"
        elif day_type == "fish" or gravy in DAL_GRAVIES:
            starch = "Rice"
        elif day_type == "chicken":
            starch = "3 Plain Parathas (Supriya) / 4 Rotis (Vivek)"
        elif day_type == "veg":
            starch = "3 Plain Parathas (Supriya) / 4 Rotis (Vivek)" if gravy in VEG_PARATHA_GRAVIES else "Rice"
        else:
            starch = "Rice"

        # ── Protein overrides ──
        if gravy in GRAVY_CONTAINS_PROTEIN:
            protein = ""
        elif day_type == "veg":
            protein = "paneer bhurji"  # all veg days get paneer bhurji

        used_week_gravies.add(gravy)

        meal = f"{gravy.title()} + {sabzi.title()}"
        if protein: meal += f" + {protein.title()}"
        meal += f" + {starch}"

        week_plan.append({
            "date": date.strftime("%Y-%m-%d"),
            "day": date.strftime("%A"),
            "day_type": day_type,
            "gravy": gravy, "sabzi": sabzi, "protein": protein,
            "lunch": meal, "dinner": meal,
        })

    return week_plan

# ── generate_shopping_list ────────────────────────────────────────────────────
def generate_shopping_list(week_plan: list, in_stock: list = None) -> list:
    in_stock = [i.lower().strip() for i in (in_stock or [])]
    def in_pantry(item): return any(s in item.lower() for s in in_stock)

    chicken_days = sum(1 for d in week_plan if d["day_type"] == "chicken")
    fish_days = sum(1 for d in week_plan if d["day_type"] in ("fish", "khichdi"))
    has_paneer = any("paneer" in d.get("gravy","") or "paneer bhurji" in d.get("protein","")
                     for d in week_plan)
    items = []

    if not in_pantry("eggs"):
        items.append({"item": "Eggs", "qty": "6 dozen", "platform": "licious", "estimatedPrice": 834})
    if chicken_days > 0 and not in_pantry("chicken breast"):
        items.append({"item": "Chicken breast", "qty": f"{chicken_days}x450g", "platform": "licious",
                      "estimatedPrice": chicken_days * 295})
    if chicken_days > 0 and not in_pantry("chicken curry cut"):
        items.append({"item": "Chicken curry cut", "qty": f"{chicken_days}x500g", "platform": "licious",
                      "estimatedPrice": chicken_days * 260})
    if fish_days > 0 and not in_pantry("mackerel"):
        items.append({"item": "Mackerel", "qty": f"{fish_days}x500g", "platform": "licious",
                      "estimatedPrice": fish_days * 350})
    if has_paneer and not in_pantry("paneer"):
        items.append({"item": "Paneer", "qty": "2x200g", "platform": "instamart", "estimatedPrice": 272})
    if not in_pantry("milk"):
        items.append({"item": "A2 Milk", "qty": "14x500ml", "platform": "instamart", "estimatedPrice": 742})
    if not in_pantry("yogurt"):
        items.append({"item": "Epigamia Yogurt", "qty": "2", "platform": "instamart", "estimatedPrice": 498})

    sabzis = list({d.get("sabzi","") for d in week_plan if d.get("sabzi") not in ("none", "")})
    items.append({"item": "Vegetables (week)", "qty": ", ".join(sabzis), "platform": "mango",
                  "estimatedPrice": 350})
    if not in_pantry("fruits"):
        items.append({"item": "Fruits (banana, blueberries, dragon fruit)", "qty": "week supply",
                      "platform": "mango", "estimatedPrice": 500})
    gravies = [d.get("gravy","") for d in week_plan]
    if any("dal" in g or "kadhi" in g or "sambar" in g for g in gravies) and not in_pantry("dal"):
        items.append({"item": "Dal / Lentils", "qty": "as needed", "platform": "mango", "estimatedPrice": 130})
    if any("rice" in d.get("lunch","").lower() for d in week_plan) and not in_pantry("rice"):
        items.append({"item": "Rice 5kg", "qty": "1", "platform": "mango", "estimatedPrice": 320})
    if any("paratha" in d.get("lunch","").lower() or "roti" in d.get("lunch","").lower()
           for d in week_plan) and not in_pantry("atta"):
        items.append({"item": "Atta 1kg", "qty": "1", "platform": "mango", "estimatedPrice": 60})
    return items

# ── format_plan_response ──────────────────────────────────────────────────────
def format_plan_response(week_plan: list) -> str:
    """Format the plan directly in Python — no LLM involved."""
    lines = ["Here's your week! \n"]
    for d in week_plan:
        day_label = DAY_LABELS.get(d["day_type"], d["day_type"].title())
        bf = "Paratha + Egg Bhurji" if d["day"] == "Sunday" else "Egg whites + ON Whey smoothie"
        lines.append(f"📅 {d['day']} -- {day_label}")
        lines.append(f"🍳 BF: {bf}")
        lines.append(f"🍛 Lunch & Dinner: {d['lunch']}")
        lines.append("")
    lines.append("Want macros, quantities, or the shopping list?")
    return "\n".join(lines)

def format_shopping_response(shopping_list: list) -> str:
    """Format shopping list directly in Python — no LLM involved."""
    lines = ["Here's your shopping list:\n"]
    total = 0
    for platform in ["licious", "instamart", "mango"]:
        platform_items = [i for i in shopping_list if i.get("platform") == platform]
        if not platform_items: continue
        labels = {"licious": "🥩 LICIOUS", "instamart": "🛍️ INSTAMART", "mango": "🏪 MANGO"}
        lines.append(labels[platform])
        for item in platform_items:
            price = item.get("estimatedPrice", 0)
            total += price
            lines.append(f"  • {item['item']} ({item['qty']}) -- Rs.{price:,}")
        lines.append("")
    lines.append(f"TOTAL: ~Rs.{total:,}")
    lines.append("(Monthly budget: Rs.38,000)")
    return "\n".join(lines)

# ── System prompt ─────────────────────────────────────────────────────────────
SYSTEM = f"""You are Sous Chef, a warm friendly meal planning agent for Supriya and Vivek in Bengaluru.

TARGETS: Supriya 1,700 kcal/130g protein | Vivek 2,200 kcal/166g protein

ROTATION: Mon=Chicken | Tue=Veg | Wed=Chicken | Thu=Veg | Fri=Fish | Sat=Chicken | Sun=Veg
Currently: {'MONSOON -- Fri is Veg (fish not fresh)' if is_monsoon else 'non-monsoon -- Fri is Fish'}

INDIAN HOME COOKING ONLY -- no Western food, no biryani, no wraps, no salads, no fusion.

BREAKFAST: 8 egg whites bhurji + ON Whey smoothie daily. Sunday: paratha + egg bhurji.

STARCH RULES: Dal/Kadhi/Santula/Sambar/Rajma -> Rice | Chole/Paneer gravies/Chicken -> Paratha | Fish -> Rice | NO roti+dal ever

SHOPPING PRICES:
Licious: Eggs Rs.139/doz x6=Rs.834 | Chicken breast Rs.295 | Curry cut Rs.260 | Mackerel Rs.350
Instamart: Paneer Rs.136x2=Rs.272 | Milk Rs.53x14=Rs.742 | Yogurt Rs.249x2=Rs.498
Mango (veggies -- cheaper than Instamart): Beetroot/Carrot Rs.99/kg | Lauki Rs.59/kg | Rice 5kg Rs.320 | Atta Rs.60
WEEKLY TOTAL: ~Rs.6,500 | MONTHLY BUDGET: Rs.38,000 (these are different!)
ONLY show macros/quantities if user asks.

When user says they had meals last week -> call save_meal() once per day mentioned.
When user says they don't like X -> call save_preference() immediately.
When user says they have/ran out of X -> call update_pantry() immediately.
Keep responses warm and SHORT."""

# ── Tools ─────────────────────────────────────────────────────────────────────
TOOLS = [
    {"type": "function", "function": {
        "name": "get_expenses",
        "description": "Get this month grocery expenses and budget status",
        "parameters": {"type": "object", "properties": {}, "required": []}
    }},
    {"type": "function", "function": {
        "name": "get_pantry",
        "description": "Get current pantry inventory",
        "parameters": {"type": "object", "properties": {}, "required": []}
    }},
    {"type": "function", "function": {
        "name": "update_pantry",
        "description": "Update pantry when user says they have or ran out of items",
        "parameters": {
            "type": "object",
            "properties": {
                "items_in_stock": {"type": "string", "description": "comma separated items in stock"},
                "items_out_of_stock": {"type": "string", "description": "comma separated items out of stock"}
            },
            "required": []
        }
    }},
    {"type": "function", "function": {
        "name": "get_preferences",
        "description": "Get saved food preferences -- avoid, replace, favourites",
        "parameters": {"type": "object", "properties": {}, "required": []}
    }},
    {"type": "function", "function": {
        "name": "save_preference",
        "description": "Save food preference when user says they don't like or want to replace something",
        "parameters": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["avoid", "favourite", "replace"]},
                "item": {"type": "string"},
                "replace_with": {"type": "string"},
                "reason": {"type": "string"}
            },
            "required": ["type", "item"]
        }
    }},
    {"type": "function", "function": {
        "name": "send_weekly_email",
        "description": "Send weekly meal plan and shopping list email to Supriya and Vivek",
        "parameters": {
            "type": "object",
            "properties": {
                "plan_text": {"type": "string"},
                "shopping_text": {"type": "string"}
            },
            "required": ["plan_text", "shopping_text"]
        }
    }},
    {"type": "function", "function": {
        "name": "save_meal",
        "description": "Save a meal that was actually eaten. Call ONCE PER DAY. If user lists 7 days, call 7 times.",
        "parameters": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "meal": {"type": "string"},
                "day_type": {"type": "string", "enum": ["chicken", "fish", "veg", "khichdi", "flex"]}
            },
            "required": ["date", "meal", "day_type"]
        }
    }},
    {"type": "function", "function": {
        "name": "log_expense",
        "description": "Log a grocery expense ONLY when user explicitly says they spent money",
        "parameters": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["licious", "instamart", "blinkit", "mango"]},
                "amount": {"type": "number"},
                "note": {"type": "string"}
            },
            "required": ["platform", "amount"]
        }
    }},
    {"type": "function", "function": {
        "name": "read_bill_image",
        "description": "Log expense from a bill image the user uploaded",
        "parameters": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "enum": ["licious", "instamart", "blinkit", "mango"]},
                "amount": {"type": "number"},
                "items": {"type": "string"},
                "note": {"type": "string"}
            },
            "required": ["platform", "amount"]
        }
    }}
]

llm_with_tools = llm.bind_tools(TOOLS)

# Vision LLM — used only for bill scanning (image-capable model)
vision_llm = ChatGroq(
    model="llama-3.2-11b-vision-preview",
    groq_api_key=os.getenv("GROQ_API_KEY"),
    temperature=0.1,
    max_tokens=400,
)

# ── DB helpers ────────────────────────────────────────────────────────────────
async def get_history() -> list:
    since = (datetime.now() - timedelta(days=14)).strftime("%Y-%m-%d")
    async with httpx.AsyncClient() as client:
        r = await client.get(
            sb_url(f"meal_plans?planned_date=gte.{since}&order=planned_date.desc&select=planned_date,lunch"),
            headers=sb_headers())
    raw = r.json()
    data = raw if isinstance(raw, list) else []
    return [{"date": d["planned_date"], "meal": d["lunch"]} for d in data]

async def save_plan(week_plan: list):
    for day in week_plan:
        async with httpx.AsyncClient() as client:
            await client.post(sb_url("meal_plans"),
                headers={**sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
                json={"planned_date": day["date"], "day_of_week": day["day"][:3],
                      "is_veg": day["day_type"] == "veg", "lunch": day["lunch"],
                      "dinner": day["dinner"],
                      "total_protein": {"chicken":162,"fish":136,"veg":112,"khichdi":136}.get(day["day_type"],130),
                      "confirmed": True})

# ── execute_tool ──────────────────────────────────────────────────────────────
async def execute_tool(name: str, args: dict) -> str:
    try:
        if name == "get_expenses":
            now = datetime.now()
            month_start = f"{now.year}-{now.month:02d}-01"
            async with httpx.AsyncClient() as client:
                r = await client.get(sb_url(f"expenses?expense_date=gte.{month_start}"), headers=sb_headers())
            data = r.json() if isinstance(r.json(), list) else []
            total = sum(e.get("amount", 0) for e in data)
            by_platform = {}
            for e in data:
                p = e.get("platform", "other")
                by_platform[p] = by_platform.get(p, 0) + e.get("amount", 0)
            days = now.day
            return json.dumps({"total": total, "by_platform": by_platform, "target": 38000,
                               "remaining": 38000 - total,
                               "projected": round((total / days) * 31) if days else 0})

        elif name == "get_pantry":
            async with httpx.AsyncClient() as client:
                r = await client.get(sb_url("pantry_inventory?select=item,in_stock&order=item"),
                                     headers=sb_headers())
            data = r.json() if isinstance(r.json(), list) else []
            return json.dumps({
                "in_stock": [d["item"] for d in data if d.get("in_stock")],
                "out_of_stock": [d["item"] for d in data if not d.get("in_stock")]
            })

        elif name == "update_pantry":
            items_in = [i.strip().lower() for i in args.get("items_in_stock","").split(",") if i.strip()]
            items_out = [i.strip().lower() for i in args.get("items_out_of_stock","").split(",") if i.strip()]
            async with httpx.AsyncClient() as client:
                for item in items_in:
                    await client.post(sb_url("pantry_inventory"),
                        headers={**sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
                        json={"item": item, "in_stock": True})
                for item in items_out:
                    await client.post(sb_url("pantry_inventory"),
                        headers={**sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
                        json={"item": item, "in_stock": False})
            return json.dumps({"success": True, "updated": items_in + items_out})

        elif name == "get_preferences":
            async with httpx.AsyncClient() as client:
                r = await client.get(sb_url("preferences?order=created_at.desc"), headers=sb_headers())
            data = r.json() if isinstance(r.json(), list) else []
            return json.dumps({
                "avoid": [p["item"] for p in data if p.get("type") == "avoid"],
                "favourites": [p["item"] for p in data if p.get("type") == "favourite"],
                "replace": {p["item"]: p.get("replace_with","") for p in data
                            if p.get("type") == "replace" and p.get("replace_with")}
            })

        elif name == "save_preference":
            ptype = args.get("type", "avoid")
            item = args.get("item", "").lower().strip()
            replace_with = args.get("replace_with", "").lower().strip()
            async with httpx.AsyncClient() as client:
                await client.post(sb_url("preferences"),
                    headers={**sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
                    json={"type": ptype, "item": item, "replace_with": replace_with,
                          "reason": args.get("reason",""), "created_at": datetime.now().isoformat()})
            msgs = {"avoid": f"Got it! Avoiding {item} in future plans.",
                    "favourite": f"Noted! Including {item} more often.",
                    "replace": f"Got it! Using {replace_with} instead of {item}."}
            return json.dumps({"success": True, "message": msgs.get(ptype, "Saved!")})

        elif name == "send_weekly_email":
            resend_key = os.getenv("RESEND_API_KEY")
            if not resend_key:
                return json.dumps({"error": "RESEND_API_KEY not set"})
            body = ("Here's your Sous Chef plan for next week.\n\n"
                    "--------------------\nWEEKLY MEAL PLAN\n--------------------\n\n"
                    + args.get("plan_text","")
                    + "\n\n--------------------\nSHOPPING LIST\n--------------------\n\n"
                    + args.get("shopping_text","")
                    + "\n\nHave a great week!\n-- Sous Chef")
            async with httpx.AsyncClient() as client:
                for email in [os.getenv("SUPRIYA_EMAIL"), os.getenv("VIVEK_EMAIL")]:
                    if email:
                        await client.post("https://api.resend.com/emails",
                            headers={"Authorization": f"Bearer {resend_key}",
                                     "Content-Type": "application/json"},
                            json={"from": "Sous Chef <noreply@resend.dev>", "to": email,
                                  "subject": "Your Week Ahead -- Sous Chef", "text": body})
            return json.dumps({"success": True,
                               "sent_to": [os.getenv("SUPRIYA_EMAIL"), os.getenv("VIVEK_EMAIL")]})

        elif name == "save_meal":
            meal_date = args.get("date", datetime.now().strftime("%Y-%m-%d"))
            meal = args.get("meal", "")
            day_type = args.get("day_type", "flex")
            try:
                dt = datetime.strptime(meal_date, "%Y-%m-%d")
                dow = dt.strftime("%A")[:3]
            except:
                dow = "Mon"
            async with httpx.AsyncClient() as client:
                await client.post(sb_url("meal_plans"),
                    headers={**sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
                    json={"planned_date": meal_date, "day_of_week": dow,
                          "is_veg": day_type == "veg", "lunch": meal, "dinner": meal,
                          "total_protein": {"chicken":162,"fish":136,"veg":112}.get(day_type,130),
                          "confirmed": True})
            return json.dumps({"success": True, "saved": f"{dow} {meal_date}: {meal}"})

        elif name == "log_expense":
            amount = args.get("amount", 0)
            if isinstance(amount, str):
                try: amount = float(amount)
                except: amount = 0
            platform = args.get("platform", "instamart").lower()
            async with httpx.AsyncClient() as client:
                await client.post(sb_url("expenses"), headers=sb_headers(),
                    json={"platform": platform, "amount": amount,
                          "note": args.get("note",""),
                          "expense_date": datetime.now().strftime("%Y-%m-%d")})
            return json.dumps({"success": True})

        elif name == "read_bill_image":
            amount = args.get("amount", 0)
            platform = args.get("platform", "mango").lower()
            note = args.get("note", args.get("items", "Bill upload"))
            async with httpx.AsyncClient() as client:
                await client.post(sb_url("expenses"), headers=sb_headers(),
                    json={"platform": platform, "amount": float(amount),
                          "note": note, "expense_date": datetime.now().strftime("%Y-%m-%d")})
            return json.dumps({"success": True, "logged": f"Rs.{float(amount):,.0f} from {platform}"})

    except Exception as e:
        return json.dumps({"error": str(e)})

# ── run_weekly_agent ──────────────────────────────────────────────────────────
async def run_weekly_agent() -> dict:
    history = await get_history()
    prefs = json.loads(await execute_tool("get_preferences", {}))
    pantry = json.loads(await execute_tool("get_pantry", {}))

    week_plan = plan_week(history, avoid=prefs.get("avoid",[]), replace=prefs.get("replace",{}))
    await save_plan(week_plan)
    shopping_list = generate_shopping_list(week_plan, in_stock=pantry.get("in_stock",[]))

    plan_text = format_plan_response(week_plan)
    shopping_text = format_shopping_response(shopping_list)

    email_result = json.loads(await execute_tool("send_weekly_email", {
        "plan_text": plan_text, "shopping_text": shopping_text
    }))
    return {"success": True, "plan": plan_text, "email_result": email_result}

# ── run_agent ─────────────────────────────────────────────────────────────────
async def run_agent(messages: list, image_base64: str = None, image_type: str = "image/jpeg") -> dict:
    now = datetime.now()
    user_msg = messages[-1].get("content", "").lower() if messages else ""

    # Detect intent
    is_logging = any(w in user_msg for w in
                     ["last week", "that was", "we had", "i had", "i ate", "we ate",
                      "log our", "log my", "log meals", "my meals"])
    wants_plan = (not is_logging and
                  any(w in user_msg for w in
                      ["plan my week", "plan week", "plan next week", "weekly menu",
                       "plan meals", "meal plan", "mon to sun", "monday to sunday"]))
    wants_today = (not is_logging and
                   any(w in user_msg for w in
                       ["plan today", "today's meal", "what should i eat today",
                        "today's plan", "plan for today"])
                   and "week" not in user_msg)
    wants_shopping = any(w in user_msg for w in
                         ["shopping list", "shopping", "groceries", "what to buy",
                          "grocery list"])

    # ── PLAN: Python generates, Python formats, no LLM ──
    if wants_plan or wants_today:
        history = await get_history()
        prefs = json.loads(await execute_tool("get_preferences", {}))
        pantry = json.loads(await execute_tool("get_pantry", {}))
        week_plan = plan_week(history, avoid=prefs.get("avoid",[]), replace=prefs.get("replace",{}))

        if wants_today:
            today_weekday = now.weekday()
            entry = week_plan[today_weekday].copy() if today_weekday < len(week_plan) else week_plan[0].copy()
            entry["date"] = now.strftime("%Y-%m-%d")
            entry["day"] = now.strftime("%A")
            week_plan = [entry]

        await save_plan(week_plan)
        shopping_list = generate_shopping_list(week_plan, in_stock=pantry.get("in_stock",[]))
        response = format_plan_response(week_plan)
        return {"response": response, "shopping_list": shopping_list, "meal_plan": None}

    # ── SHOPPING: Python generates, Python formats, no LLM ──
    if wants_shopping:
        history = await get_history()
        prefs = json.loads(await execute_tool("get_preferences", {}))
        pantry = json.loads(await execute_tool("get_pantry", {}))
        week_plan = plan_week(history, avoid=prefs.get("avoid",[]), replace=prefs.get("replace",{}))
        shopping_list = generate_shopping_list(week_plan, in_stock=pantry.get("in_stock",[]))
        response = format_shopping_response(shopping_list)
        return {"response": response, "shopping_list": shopping_list, "meal_plan": None}

    # ── EVERYTHING ELSE: LLM handles conversation ──
    chat_messages = [
        SystemMessage(content=SYSTEM),
        HumanMessage(content=f"[Today: {now.strftime('%A %d %B %Y')}]"),
    ]
    for m in messages[-4:]:
        if m.get("role") == "user":
            if image_base64 and m == messages[-1]:
                chat_messages.append(HumanMessage(content=[
                    {"type": "text", "text": m["content"] or "Read this bill and log the expense."},
                    {"type": "image_url", "image_url": {"url": f"data:{image_type};base64,{image_base64}"}}
                ]))
            else:
                chat_messages.append(HumanMessage(content=m["content"]))
        elif m.get("role") == "assistant":
            chat_messages.append(AIMessage(content=m.get("content", "")))

    for _ in range(10):
        response = llm_with_tools.invoke(chat_messages)
        chat_messages.append(response)
        if not response.tool_calls:
            break
        for tc in response.tool_calls:
            result = await execute_tool(tc["name"], tc.get("args", {}))
            chat_messages.append(ToolMessage(content=result, tool_call_id=tc["id"]))

    final = ""
    for msg in reversed(chat_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final = msg.content
            break

    return {"response": final.strip(), "shopping_list": None, "meal_plan": None}

# ── run_vision_agent ──────────────────────────────────────────────────────────
async def run_vision_agent(image_base64: str, image_type: str = "image/jpeg") -> dict:
    """Scan a grocery bill image, extract total + items, log the expense."""
    prompt = (
        "You are scanning an Indian grocery receipt. Extract:\n"
        "1. Store name — map to one of: licious, instamart, blinkit, mango, or other\n"
        "2. Total amount paid (number only, no currency symbol)\n"
        "3. Key items as a short comma-separated list\n\n"
        "Reply ONLY with valid JSON, no extra text:\n"
        '{"platform":"instamart","amount":890,"items":"chicken breast x2, eggs 6doz","note":"Instamart grocery"}\n\n'
        'If the image is unreadable, reply: {"error":"unclear"}'
    )
    msg = HumanMessage(content=[
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": f"data:{image_type};base64,{image_base64}"}},
    ])
    try:
        resp = vision_llm.invoke([msg])
        text = resp.content.strip()
        match = re.search(r'\{.*?\}', text, re.DOTALL)
        data = json.loads(match.group()) if match else {"error": "no json"}
    except Exception as exc:
        data = {"error": str(exc)}

    if "error" in data:
        return {
            "response": "Couldn't read that bill — try a clearer, well-lit photo!",
            "shopping_list": None, "meal_plan": None,
        }

    platform = data.get("platform", "mango").lower()
    amount = float(data.get("amount", 0))
    note = data.get("note") or data.get("items") or "Bill scan"
    items = data.get("items", "")

    await execute_tool("log_expense", {"platform": platform, "amount": amount, "note": note})

    return {
        "response": (
            f"Logged ₹{amount:,.0f} from {platform.title()}.\n\n"
            f"{items}\n\n"
            "Added to this month's spend ✅"
        ),
        "shopping_list": None,
        "meal_plan": None,
    }