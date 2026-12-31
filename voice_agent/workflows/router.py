from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

from backend.integrations.company_data import CompanyError
from voice_agent.monitoring.events import log
from voice_agent.validation import catalogue
from voice_agent.validation.reply import UNKNOWN, Action, Conversation

PROMPT = (Path(__file__).parents[1] / "prompts/instructions.txt").read_text(
    encoding="utf8"
)
TOOL = {
    "type": "function",
    "function": {
        "name": "receptionist",
        "description": "Answer one question using the read-only fictional catalogue or a safe conversational response.",
        "strict": True,
        "parameters": Action.model_json_schema(),
    },
}


class Router:
    def __init__(self, client, model, stop, mode="synthetic"):
        self.client = client
        self.model = model
        self.stop = stop
        self.turns = 0
        self.characters = 0
        if mode not in ("synthetic", "snapshot"):
            raise ValueError
        self.snapshot = mode == "snapshot"
        self.state = (
            catalogue.VehicleConversation() if self.snapshot else Conversation()
        )
        self.prompt = catalogue.PROMPT if self.snapshot else PROMPT
        self.greeting = (
            catalogue.GREETING
            if self.snapshot
            else f"Hello, I'm the AI receptionist for {self.state.data.company.name}, a fictional demo. How can I help?"
        )
        self.tool = (
            {
                "type": "function",
                "function": {
                    "name": "receptionist",
                    "description": "Read-only vehicle catalogue request",
                    "strict": True,
                    "parameters": catalogue.VehicleAction.model_json_schema(),
                },
            }
            if self.snapshot
            else TOOL
        )

    async def respond(self, messages):
        if not messages or messages[-1]["role"] != "user":
            return None
        if self.snapshot:
            # Do not forward previously spoken database results as model context.
            messages = [messages[-1]]
        self.turns += 1
        if self.turns > 12:
            self.stop("turn_limit")
            return None
        start = perf_counter()
        try:
            result = await self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": self.prompt}, *messages[-6:]],
                tools=[self.tool],
                tool_choice={"type": "function", "function": {"name": "receptionist"}},
                parallel_tool_calls=False,
                max_completion_tokens=100,
                temperature=0,
            )
        except Exception:
            self.stop("openai_failure")
            return None
        usage = result.usage
        log(
            "gpt",
            seconds=perf_counter() - start,
            input_tokens=getattr(usage, "prompt_tokens", None),
            output_tokens=getattr(usage, "completion_tokens", None),
        )
        start = perf_counter()
        try:
            calls = result.choices[0].message.tool_calls
            if not calls or len(calls) != 1 or calls[0].function.name != "receptionist":
                raise ValueError
            if self.snapshot:
                action = catalogue.VehicleAction.model_validate_json(
                    calls[0].function.arguments
                )
                text = await self.state.reply(action, messages[-1]["content"])
            else:
                action = Action.model_validate_json(calls[0].function.arguments)
                text = self.state.reply(action, messages[-1]["content"])
            log("tool", seconds=perf_counter() - start)
            if text == UNKNOWN:
                log("unconfirmed")
        except (ValidationError, CompanyError, ValueError, IndexError, AttributeError):
            log("validation_failure")
            text = catalogue.UNCONFIRMED if self.snapshot else UNKNOWN
        self.characters += len(text)
        if self.characters > 1600:
            self.stop("speech_limit")
            return None
        return text
