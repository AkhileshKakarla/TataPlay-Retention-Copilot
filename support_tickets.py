"""LangChain prompting and validated JSON extraction for support tickets."""

from collections import Counter
import json

from langchain_core.exceptions import OutputParserException
from langchain_core.output_parsers import PydanticOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field
from typing import Literal

from llm_client import call_llm

LABELS = ("billing", "signal", "plan_change", "cancellation")
WEAK = "TICKET CLASSIFIER. Classify the ticket."
STRONG = (
    "TICKET CLASSIFIER. You are a support ticket classifier. Identify the customer's "
    "primary intent. Return only the label from billing, signal, plan_change, "
    "cancellation. Do not create new labels."
)
ROLES = {"system": "system", "human": "user", "ai": "assistant"}


class TicketRecord(BaseModel):
    subscriber_id: str | None
    category: Literal["billing", "signal", "plan_change", "cancellation", "other"]
    urgency: int = Field(ge=1, le=5)
    wants_refund: bool


def prompt_messages(prompt):
    return [{"role": ROLES[message.type], "content": message.content}
            for message in prompt.to_messages()]


def classify_chain(instructions, call=call_llm):
    prompt = ChatPromptTemplate.from_messages([
        ("system", "{instructions}"), ("human", "{ticket}"),
    ]).partial(instructions=instructions)

    def generate(value):
        return call(prompt_messages(value))

    return prompt | generate | StrOutputParser()


def parse_with_retry(messages, parser, call=call_llm, validate=None, *, retry_context=""):
    """Return a validated record, attempt count and first response, or manual review."""
    conversation = list(messages)
    first = None
    for attempt in range(1, 4):
        response = call(conversation)
        if attempt == 1:
            first = response
        try:
            # Require complete JSON even when the parser can repair partial output.
            json.loads(response)
            record = parser.parse(response)
            if validate is not None:
                validate(record)
            return record, attempt, first
        except (OutputParserException, ValueError) as error:
            feedback = f"VALIDATION ERROR: {error}"
            if retry_context:
                feedback += f"\n\n{retry_context}"
            conversation.extend([
                {"role": "assistant", "content": response},
                {"role": "user", "content": feedback},
            ])
    return None, 3, first


def extract_ticket(ticket, call=call_llm):
    parser = PydanticOutputParser(pydantic_object=TicketRecord)
    prompt = ChatPromptTemplate.from_messages([
        ("system", "TICKET EXTRACTOR. Extract the requested fields. {format_instructions}"),
        ("human", "{ticket}"),
    ]).partial(format_instructions=parser.get_format_instructions())
    return parse_with_retry(prompt_messages(prompt.invoke({"ticket": ticket})), parser, call)


def extraction_failure(response):
    """Describe failures in first-attempt responses without inspecting mock internals."""
    try:
        value = json.loads(response)
    except json.JSONDecodeError:
        return Counter({"invalid JSON": 1,
                        "wrapped response" if response.startswith("Sure!") else "unreadable": 1})
    counts = Counter({"schema violation": 1})
    if value.get("urgency") == 7:
        counts["urgency=7"] += 1
    if value.get("category") not in (*LABELS, "other"):
        counts["invalid category"] += 1
    return counts
