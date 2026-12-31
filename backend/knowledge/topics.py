"""Small local bilingual concept index. No model or network dependency."""

import re
from functools import lru_cache

GROUPS = {
    "hours": (
        "hours",
        "opening",
        "open",
        "closing",
        "close",
        "opens",
        "weekend",
        "විවෘත",
        "වේලාව",
        "වෙලාව",
        "අරින",
        "වහන",
    ),
    "branches": (
        "location",
        "locations",
        "located",
        "branch",
        "branches",
        "address",
        "offices",
        "directions",
        "showroom",
        "ශාඛා",
        "ශාඛාව",
        "ලිපිනය",
        "ස්ථානය",
    ),
    "contact": (
        "telephone",
        "phone",
        "contact",
        "email",
        "reach",
        "hotline",
        "call",
        "දුරකථන",
        "අමතන්න",
        "සම්බන්ධ",
    ),
    "warranty": ("warranty", "warranties", "guarantee", "coverage", "වගකීම"),
    "services": (
        "service",
        "services",
        "maintenance",
        "servicing",
        "repairs",
        "repair",
        "සේවා",
    ),
    "sales": (
        "buy",
        "buying",
        "sales",
        "procedure",
        "procedures",
        "purchasing",
        "process",
        "මිලදී",
        "ක්‍රියාවලිය",
    ),
    "faq": ("faq", "faqs", "frequently", "questions", "ප්‍රශ්න"),
    "company": (
        "company",
        "business",
        "organisation",
        "organization",
        "introduction",
        "සමාගම",
        "ව්‍යාපාරය",
    ),
}
INDEX = {word: key for key, words in GROUPS.items() for word in words}
STOP = set(
    "a an are about can could do does for from how i is it me of please tell the to what where you your when which us this that at will be my in and on".split()
)


def tokens(value):
    return re.findall(r"[a-z0-9]+|[\u0d80-\u0dff\u200d]+", value.casefold())


def topics(value):
    found = {INDEX[t] for t in tokens(value) if t in INDEX}
    if len(found) > 1:
        found.discard("company")
    return found


@lru_cache(maxsize=128)
def expansion(topic):
    # Cache only constant vocabulary. Approval and answer changes apply immediately.
    return GROUPS[topic]


def terms(value):
    words = list(
        dict.fromkeys(t for t in tokens(value) if t not in STOP and len(t) <= 64)
    )
    extra = [w for key in sorted(topics(value)) for w in expansion(key)]
    return list(dict.fromkeys(words[:12] + extra))[:28]


def relevance(question, descriptor):
    wanted = topics(question)
    known = topics(descriptor)
    if wanted and not wanted <= known:
        return False
    q = set(tokens(question)) - STOP
    d = set(tokens(descriptor)) - STOP
    if not wanted and (not q or len(q.intersection(d)) / len(q) < 0.6):
        return False
    # A general policy cannot substantiate a specific exception.
    qualifiers = set(
        "sunday monday tuesday wednesday thursday friday saturday holiday holidays colombo kandy galle jaffna".split()
    )
    if (q & qualifiers) - d:
        return False
    if (d & qualifiers) - q:
        return False
    return True
