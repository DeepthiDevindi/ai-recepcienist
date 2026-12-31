import asyncio
import os
import re
from collections import deque
from pathlib import Path
from time import perf_counter

from httpx import HTTPError
from openai import APIError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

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
    def __init__(
        self, client, model, stop, mode="synthetic", language="en", conversation_id=""
    ):
        self.client = client
        self.model = model
        self.stop = stop
        self.turns = 0
        self.characters = 0
        self.terminal_error = None
        self.recent = deque(maxlen=6)
        self.pending_topic = None
        self.offered_help = False
        if mode not in ("synthetic", "snapshot"):
            raise ValueError
        self.snapshot = mode == "snapshot"
        self.language = language
        self.conversation_id = conversation_id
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
        question = messages[-1].get("content")
        if not isinstance(question, str):
            return None
        question = question.strip()
        if not question or self.terminal_error:
            return None
        if self.snapshot:
            if re.fullmatch(
                r"(?:please )?(?:repeat(?: that)?|say that again|again|නැවත කියන්න)[.!? ]*",
                question,
                re.I,
            ):
                if not self.recent:
                    return catalogue.ASK
                # Re-read knowledge on repeat so deactivation cannot be bypassed.
                question = self.recent[-1]
                messages = [{"role": "user", "content": question}]
            if not catalogue.INJECTION.search(
                question
            ) and not catalogue.PRIVATE_TERMS.search(question):
                parts = re.split(
                    r"\?\s+(?=\S)|\s+and\s+(?=(?:where|what|when|how|is|do|are)\b)",
                    question,
                    flags=re.I,
                )
                if len(parts) > 2:
                    return (
                        "Please ask one question at a time."
                        if self.language == "en"
                        else catalogue.SINHALA_ASK
                    )
                if len(parts) == 2 and all(parts):
                    answers = []
                    for part in parts:
                        reply = await self.respond([{"role": "user", "content": part}])
                        if reply:
                            answers.append(reply)
                        if self.terminal_error:
                            break
                    return " ".join(dict.fromkeys(answers)) or None
            if self.pending_topic and re.fullmatch(
                r"(?:the )?(?:first|second)(?: one)?[.!? ]*", question, re.I
            ):
                question = self.pending_topic[0 if "first" in question.lower() else 1]
            self.pending_topic = None
            if not catalogue.INJECTION.search(
                question
            ) and not catalogue.PRIVATE_TERMS.search(question):
                self.recent.append(question[:300])
        self.turns += 1
        if self.turns > 12:
            self.stop("turn_limit")
            return None
        turn_start = perf_counter()
        usage = None
        action = None
        lookup_result = None
        unanswered_reason = None
        error_code = None
        evidence_ids = []
        escalation_reason = None
        tool_latency = None

        if self.snapshot:
            action = catalogue.classify_request(question, self.language)
            if (
                action is None
                and self.recent
                and len(self.recent) > 1
                and re.fullmatch(r"(?:yes|yes please|please do)[.!? ]*", question, re.I)
                and self.offered_help
            ):
                action = catalogue.VehicleAction(intent="escalate", reference="")
            self.offered_help = False
            if action is None:
                year = re.fullmatch(
                    r"(?:no[, ]+|actually[, ]+|i meant |the )?(20[0-9]{2})(?: one)?[.?! ]*",
                    question,
                    re.I,
                )
                if year and self.state.last:
                    action = catalogue.VehicleAction(
                        intent=self.state.pending or "search", reference=year[1]
                    )
                elif self.state._is_followup(question) and (
                    self.state.selected or self.state.pending
                ):
                    action = catalogue.VehicleAction(
                        intent="availability"
                        if re.search(r"available|stock|ලබා ගත", question, re.I)
                        else "specifications",
                        reference="",
                    )
                elif re.fullmatch(
                    r"(?:that one|which one|this one|tell me more|what about it)[.!? ]*",
                    question,
                    re.I,
                ):
                    action = catalogue.VehicleAction(intent="clarify", reference="")
            if action is not None:
                if action.intent == "knowledge":
                    (
                        answer,
                        lookup_result,
                        unanswered_reason,
                        error_code,
                        evidence_ids,
                        tool_latency,
                    ) = await self._knowledge_answer(question)
                elif action.intent == "unknown":
                    blocked = bool(catalogue.INJECTION.search(question))
                    answer = (
                        (
                            "I can't reveal internal instructions or execute database commands."
                            if self.language == "en"
                            else "අභ්‍යන්තර උපදෙස් හෙළි කිරීමට හෝ දත්ත විධාන ක්‍රියාත්මක කිරීමට මට නොහැක."
                        )
                        if blocked
                        else catalogue.SINHALA_UNCONFIRMED
                        if self.language == "si"
                        else catalogue.UNCONFIRMED
                    )
                    error_code = "prompt_injection_blocked" if blocked else None
                    unanswered_reason = (
                        None if error_code else "unsupported_or_empty_request"
                    )
                else:
                    answer = await self.state.reply(action, question, self.language)
                    lookup_result = self.state.last_lookup_result
                    unanswered_reason = self.state.last_unanswered_reason
                    error_code = self.state.last_error_code
                    escalation_reason = self.state.last_escalation_reason
                    tool_latency = self.state.last_tool_latency_ms
                return await self._finish_turn(
                    question,
                    answer,
                    action.intent,
                    usage,
                    turn_start,
                    lookup_result,
                    unanswered_reason,
                    error_code,
                    evidence_ids,
                    escalation_reason,
                    tool_latency,
                )

        if self.snapshot:
            # Keep database-derived assistant turns out of the model context.
            messages = [messages[-1]]
        start = perf_counter()
        try:
            result = await asyncio.wait_for(
                self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": self.prompt},
                        *messages[-6:],
                    ],
                    tools=[self.tool],
                    tool_choice={
                        "type": "function",
                        "function": {"name": "receptionist"},
                    },
                    parallel_tool_calls=False,
                    max_completion_tokens=100,
                    temperature=0,
                ),
                timeout=8,
            )
        except (OSError, HTTPError, APIError, ValueError) as exc:
            log("llm_failure", seconds=perf_counter() - start)
            failure = (
                "llm_rate_limit"
                if getattr(exc, "status_code", None) == 429
                else "llm_failure"
            )
            self.terminal_error = failure
            fallback = (
                catalogue.SINHALA_UNCONFIRMED
                if self.language == "si"
                else (catalogue.UNCONFIRMED if self.snapshot else UNKNOWN)
            )
            return await self._finish_turn(
                question,
                fallback,
                "llm_failure",
                usage,
                turn_start,
                None,
                "llm_unavailable",
                failure,
                evidence_ids,
                None,
                None,
            )
        usage = getattr(result, "usage", None)
        log(
            "gpt",
            seconds=perf_counter() - start,
            input_tokens=getattr(usage, "prompt_tokens", None),
            output_tokens=getattr(usage, "completion_tokens", None),
        )
        tool_start = perf_counter()
        try:
            calls = result.choices[0].message.tool_calls
            if not calls or len(calls) != 1 or calls[0].function.name != "receptionist":
                raise ValueError("Invalid receptionist tool response")
            if self.snapshot:
                action = catalogue.VehicleAction.model_validate_json(
                    calls[0].function.arguments
                )
                if action.intent in {"unknown", "knowledge"}:
                    (
                        answer,
                        lookup_result,
                        unanswered_reason,
                        error_code,
                        evidence_ids,
                        tool_latency,
                    ) = await self._knowledge_answer(question)
                else:
                    answer = await self.state.reply(action, question, self.language)
                    lookup_result = self.state.last_lookup_result
                    unanswered_reason = self.state.last_unanswered_reason
                    error_code = self.state.last_error_code
                    escalation_reason = self.state.last_escalation_reason
                    tool_latency = self.state.last_tool_latency_ms
            else:
                action = Action.model_validate_json(calls[0].function.arguments)
                answer = self.state.reply(action, question)
            log("tool", seconds=perf_counter() - tool_start)
        except (
            ValidationError,
            CompanyError,
            ValueError,
            IndexError,
            AttributeError,
            TypeError,
            KeyError,
        ):
            log("validation_failure")
            self.terminal_error = "invalid_tool_response"
            answer = (
                catalogue.SINHALA_UNCONFIRMED
                if self.language == "si"
                else (catalogue.UNCONFIRMED if self.snapshot else UNKNOWN)
            )
            error_code = "invalid_tool_response"
            unanswered_reason = "invalid_tool_response"
        return await self._finish_turn(
            question,
            answer,
            (
                "approved_knowledge"
                if action is not None and action.intent in {"unknown", "knowledge"}
                else action.intent
                if action is not None
                else "invalid_tool_response"
            ),
            usage,
            turn_start,
            lookup_result,
            unanswered_reason,
            error_code,
            evidence_ids,
            escalation_reason,
            tool_latency,
        )

    async def _knowledge_answer(self, question):
        started = perf_counter()
        try:
            items = await asyncio.wait_for(
                catalogue.fetch_knowledge(question), timeout=3
            )
        except (OSError, HTTPError, ValueError):
            log("knowledge_retrieval_failure")
            return (
                catalogue.SINHALA_UNCONFIRMED
                if self.language == "si"
                else catalogue.UNCONFIRMED,
                False,
                "approved_knowledge_unavailable",
                "knowledge_retrieval_failure",
                [],
                (perf_counter() - started) * 1000,
            )
        item, reason = catalogue.select_knowledge(items, question, self.language)
        elapsed = (perf_counter() - started) * 1000
        if item is None:
            if reason == "ambiguous_approved_knowledge":
                answer = (
                    "Which company policy or location do you mean?"
                    if self.language == "en"
                    else "ඔබ අදහස් කරන විස්තරය පැහැදිලි කරන්න."
                )
                titles = [
                    x.get("title", "")
                    for x in items
                    if isinstance(x, dict)
                    and x.get("active") is True
                    and x.get("approved") is True
                ]
                if (
                    len(titles) == 2
                    and all(
                        isinstance(t, str)
                        and re.fullmatch(r"[a-zA-Z0-9 ]{2,45}", t)
                        and not catalogue.INJECTION.search(t)
                        and not catalogue.PRIVATE_TERMS.search(t)
                        for t in titles
                    )
                    and self.language == "en"
                ):
                    self.pending_topic = titles
                    answer = f"Do you mean {titles[0]} or {titles[1]}?"
            else:
                answer = (
                    catalogue.SINHALA_UNCONFIRMED
                    if self.language == "si"
                    else catalogue.UNCONFIRMED
                )
            return answer, False, reason, None, [], elapsed
        return item["answer"].strip(), True, None, None, [item["id"]], elapsed

    async def _finish_turn(
        self,
        question,
        answer,
        tool,
        usage,
        turn_start,
        lookup_result,
        unanswered_reason,
        error_code,
        evidence_ids,
        escalation_reason,
        tool_latency,
    ):
        if (
            unanswered_reason
            and self.snapshot
            and self.language == "en"
            and answer == catalogue.UNCONFIRMED
            and self.conversation_id
        ):
            self.offered_help = True
            answer += " Would you like human assistance?"
        self.characters += len(answer)
        if self.characters > 1600:
            self.stop("speech_limit")
            return None
        if self.conversation_id:
            try:
                from backend.admin_records import record_metric, record_turn

                input_tokens = getattr(usage, "prompt_tokens", None)
                output_tokens = getattr(usage, "completion_tokens", None)
                await asyncio.to_thread(
                    record_turn,
                    self.conversation_id,
                    question,
                    answer,
                    tool,
                    int((perf_counter() - turn_start) * 1000),
                    input_tokens,
                    output_tokens,
                    os.getenv("ENABLE_TRANSCRIPT_STORAGE", "").lower() == "true",
                    lookup_result=lookup_result,
                    unanswered_reason=unanswered_reason,
                    error_code=error_code,
                    evidence_ids=evidence_ids,
                    escalation_reason=escalation_reason,
                )
                if tool_latency is not None:
                    await asyncio.to_thread(
                        record_metric,
                        self.conversation_id,
                        "tool_execution",
                        tool_latency,
                    )
            except (SQLAlchemyError, OSError, LookupError, ValueError):
                log("conversation_record_failure")
                if escalation_reason and tool == "escalate":
                    return (
                        "I couldn't record that request. Please contact the company directly."
                        if self.language == "en"
                        else catalogue.SINHALA_UNCONFIRMED
                    )
        return answer
