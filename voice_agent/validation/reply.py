import re
from typing import Literal

from pydantic import Field

from backend.integrations.company_data import Lookup, Record, Search, StockRequest
from backend.tools.demo import Hardware

SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(n: int) -> str:
    if not 0 <= n < 100_000_000:
        raise ValueError
    if n < 20:
        return SMALL[n]
    for scale, label in [
        (1000000, " million"),
        (1000, " thousand"),
        (100, " hundred"),
        (10, ""),
    ]:
        if n >= scale:
            q, r = divmod(n, scale)
            prefix = words(q) + label if label else TENS[q]
            return prefix + (
                (" and " if scale >= 100 and r < 100 else " ") + words(r) if r else ""
            )
    raise ValueError


def speak(name):
    return re.sub(
        r"\b(\d+) (mm|kg|litres)\b",
        lambda m: (
            words(int(m[1]))
            + " "
            + {"mm": "millimetres", "kg": "kilograms", "litres": "litres"}[m[2]]
        ),
        name,
    )


def hour(n):
    return words(n % 12 or 12) + (" AM" if n < 12 else " PM")


class Action(Record):
    intent: Literal[
        "company",
        "hours",
        "search",
        "details",
        "price",
        "stock",
        "total",
        "clarify",
        "unsupported",
        "greet",
        "thanks",
        "goodbye",
        "unknown",
    ]
    product: str = Field(max_length=128)
    quantity: int = Field(strict=True, ge=1, le=9999)


UNKNOWN = "I'm sorry, I can't confirm that information in this demo."
CLARIFY = "Which product and size do you mean?"


class Conversation:
    def __init__(self):
        self.data = Hardware()
        self.last = None

    def reply(self, a: Action, text: str):
        company = self.data.company
        if a.intent == "hours":
            return (
                "Monday to Saturday, "
                + " to ".join(map(hour, company.weekdays))
                + ". Sunday, "
                + " to ".join(map(hour, company.sunday))
                + "."
            )
        if a.intent == "search" and not a.product:
            return (
                "Our demo catalogue includes "
                + ", ".join(
                    speak(p.name)
                    for p in self.data.search(Search(tenant="demo", query="all"))
                )
                + "."
            )
        fixed = {
            "company": f"This is {company.name}, a fictional hardware company.",
            "clarify": CLARIFY,
            "unsupported": "I can answer product and hours questions, but I can't place orders or make bookings.",
            "thanks": "You're welcome. Is there anything else I can help with?",
            "greet": "Hello, how can I help you today?",
            "goodbye": "Thank you for calling. Have a lovely day.",
            "unknown": UNKNOWN,
        }
        if a.intent in fixed:
            if a.intent in ("unknown", "clarify"):
                self.last = None
            return fixed[a.intent]
        query = a.product.strip().casefold()
        source = text.casefold()
        # Use memory only for pronouns and quantity follow-ups, never for a new noun.
        followup = set(
            "how much what about is are the it that this those they does cost price of for and in stock do you have available would be please bag bags length lengths unit units each a single per hundred thousand total will me can tell its".split()
            + SMALL
            + TENS
        )
        if query in (
            "it",
            "this",
            "that",
            "those",
            "them",
            "one bag",
            "bag",
            "bags",
        ) or (
            self.last
            and query not in source
            and any(x.code == self.last and query in x.aliases for x in self.data.items)
        ):
            query = ""
        if query:
            self.last = None
            if query not in source:
                return UNKNOWN
        elif self.last and set(re.findall(r"[a-z]+", source)) <= followup:
            query = self.last
        else:
            return CLARIFY
        mentioned = [
            item
            for item in self.data.items
            if any(
                re.search(r"\b" + re.escape(term) + r"\b", source)
                for term in item.aliases
            )
        ]
        if len(mentioned) > 1:
            self.last = None
            return CLARIFY
        hits = self.data.search(Search(tenant="demo", query=query))
        if not hits:
            return UNKNOWN
        if len(hits) != 1:
            return CLARIFY
        p = hits[0]
        self.last = p.code
        key = Lookup(tenant="demo", code=p.code)
        name = speak(self.data.product(key).name)
        if a.intent == "stock":
            stock = self.data.stock(StockRequest(**key.model_dump(), branch="demo"))
            return f"{name} has {words(stock.count)} {p.unit}s in stock."
        if a.intent in ("price", "total"):
            n = a.quantity if a.intent == "total" else 1
            if n > 1 and not re.search(
                r"\b(" + str(n) + "|" + words(n) + r")\b", source.replace("-", " ")
            ):
                return "How many would you like?"
            amount = self.data.total(key, n).amount
            return f"{name}, {words(n)} {p.unit}{'s' if n > 1 else ''}, costs {words(int(amount))} rupees."
        return f"We list {name} in our demo catalogue."
