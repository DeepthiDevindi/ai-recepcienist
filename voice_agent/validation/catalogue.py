"""Never send database rows to GPT. Only emit reviewed, templated fields."""

import re
from pathlib import Path
from typing import Literal

import httpx
from pydantic import Field, ValidationError

from backend.integrations.company_data import Record
from backend.integrations.company_data.catalogue import Results, VehicleQuery


class VehicleAction(Record):
    intent: Literal[
        "search",
        "specifications",
        "availability",
        "price",
        "private",
        "unknown",
        "greet",
        "goodbye",
    ]
    reference: str = Field(max_length=80)


GREETING = "Hello, I'm an AI receptionist. I can check vehicle listings from a database snapshot. How can I help?"
PROMPT = """You are a professional English AI receptionist. Call the receptionist tool only.
Copy the complete vehicle make, model, variant and year as spoken into reference, without other words. Preserve unknown models. Leave it empty for a follow-up about the same vehicle. Use the year alone to clarify a previous search. Requests for customer, account, chassis, invoice or internal details are private. Never invent facts. Use unknown for hours, bookings, services or unrelated questions."""
UNCONFIRMED = "I can't confirm that from the vehicle snapshot."
PRIVATE = "I can't disclose private or internal information."
PRICE = "I can't confirm a customer price. Please check with the sales team."
ASK = "Which make, model and year do you mean?"


async def fetch(query: VehicleQuery):
    async with httpx.AsyncClient(trust_env=False, timeout=4) as client:
        response = await client.post(
            "http://127.0.0.1:8080/internal/catalogue",
            json=query.model_dump(),
            headers={"X-Worker": Path(".snapshot/bridge").read_text()},
        )
        response.raise_for_status()
        return Results.model_validate(response.json())


class VehicleConversation:
    def __init__(self):
        self.last = ""
        self.pending = None

    async def reply(self, action: VehicleAction, spoken: str):
        intent = action.intent
        if intent == "private" or re.search(
            r"\b(customer|chassis|owner|phone|address|invoice|password|profit|payment|costs?|investor|nic|registration|private|purchase)\b",
            spoken,
            re.I,
        ):
            return PRIVATE
        if intent == "price" or re.search(
            r"\b(price|prices|how much|rupees|discount)\b", spoken, re.I
        ):
            return PRICE
        if intent == "greet":
            return GREETING
        if intent == "goodbye":
            return "Thank you for calling. Goodbye."
        if intent == "unknown":
            return UNCONFIRMED
        source = re.findall("[A-Z0-9]+", spoken.upper())
        query = action.reference.strip().upper()
        if query and not all(word in source for word in query.split()):
            return ASK
        if not query:
            if not self.last or not set(source) <= set(
                "WHAT ABOUT IT ITS THAT THIS ONE THE IS CURRENTLY AVAILABLE STOCK IN ANY DO DOES YOU HAVE COLOR COLOUR YEAR ENGINE SIZE CAPACITY TRANSMISSION FUEL TYPE CONDITION SPECIFICATIONS DETAILS CAN TELL ME MORE PLEASE AUTOMATIC HYBRID AND S".split()
            ):
                return ASK
            query = self.last
        elif re.fullmatch(r"20[0-9]{2}", query) and self.last:
            query = re.sub(r"\b20[0-9]{2}\b", "", self.last) + " " + query
            intent = self.pending or intent
        self.last = ""
        self.pending = None
        try:
            req = VehicleQuery(query=query)
            result = await fetch(req)
        except (OSError, httpx.HTTPError, ValidationError, ValueError):
            return UNCONFIRMED
        if not result.listings:
            return UNCONFIRMED
        self.last = req.query
        if len(result.listings) != 1:
            self.pending = intent
            years = sorted({str(x.year) for x in result.listings})
            return "Several listings match. " + (
                "Which year, " + " or ".join(years) + "?" if len(years) > 1 else ASK
            )
        v = result.listings[0]
        name = f"{v.year} {v.make} {v.model}"
        self.last = name
        if intent == "availability":
            if not v.status:
                return "The snapshot doesn't confirm a listing status. Current availability is unknown."
            return f"The snapshot marked the {name} as available. I can't confirm current availability."
        if re.search(
            r"\b(mileage|warranty|kilometres|range|seats|horsepower|battery)\b",
            spoken,
            re.I,
        ):
            return UNCONFIRMED
        attributes = [
            v.color,
            v.fuel_type,
            v.transmission,
            v.vehicle_condition,
            f"{v.engine_cc} cc" if v.engine_cc else None,
        ]
        details = ", ".join(x for x in attributes if x)
        return (
            f"The snapshot lists the {name}."
            + (" Recorded details include " + details + "." if details else "")
            + (" Some details are unconfirmed." if None in attributes else "")
        )
