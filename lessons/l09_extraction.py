"""Lesson 9 - Structured extraction from messy input.

The most common real-world use of LLMs: turn an email, a chat message, a PDF
or a photo into a typed object your code can act on.

Rules of thumb shown here:
* Anything the text may not mention is Optional with a default: tell the
  model to leave it empty rather than guess (guessing = hallucinated data).
* Literals/enums for categories, Field(description=...) as inline prompts.
* Give the model the context it can't know, e.g. today's date for "next Friday".
* Validate against the source: every extracted title must appear in the text.

Works on small local models (via NativeOutput, see common.structured).
Pass a file to extract from a PDF or image instead (needs a multimodal model):

    uv run python -m lessons.l09_extraction path/to/order.pdf
"""

import mimetypes
import sys
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext

from lessons.common import get_model, structured


class OrderLine(BaseModel):
    title: str = Field(description="Book title only, as written by the customer")
    author: str | None = None
    quantity: int = Field(1, ge=1)
    format: Literal["paperback", "hardcover", "ebook"] | None = None


class Address(BaseModel):
    street: str
    city: str
    postcode: str | None = None
    country: str | None = None


class CustomerRequest(BaseModel):
    customer_name: str | None = None
    email: str | None = None
    items: list[OrderLine] = Field(default_factory=list)
    shipping_address: Address | None = None
    needed_by: date | None = Field(None, description="Deadline as an ISO date, resolved from relative dates")
    is_gift: bool = False
    sentiment: Literal["positive", "neutral", "negative"]
    open_questions: list[str] = Field(
        default_factory=list, description="Questions the customer asked that still need an answer"
    )


agent = Agent(
    get_model(),
    output_type=structured(CustomerRequest),
    retries=2,
    instructions=(
        "Extract the customer's request into the schema. Use only information stated in the input: "
        "if something isn't mentioned, leave the field empty instead of guessing."
    ),
)


@agent.instructions
def today() -> str:
    return f"Today is {date.today():%A %Y-%m-%d}."


@agent.output_validator
def titles_must_come_from_the_source(ctx: RunContext[None], req: CustomerRequest) -> CustomerRequest:
    if isinstance(ctx.prompt, str):  # we can only check text inputs
        invented = [i.title for i in req.items if i.title.lower() not in ctx.prompt.lower()]
        if invented:
            raise ModelRetry(f"These titles don't appear in the message: {invented}. Copy titles verbatim.")
    return req


EMAIL = """Hi there! Ada Byrne here (ada.byrne@example.com).
I'd need 2 hardcover copies of Dune and one of Foundation by Asimov - it's a birthday
present for my brother so please wrap it!! Ship to 12 Elm Street, Dublin D04 X2Y2, Ireland.
Any chance they arrive before next Friday? Also, do you have Neuromancer as an ebook?
Thanks, Ada"""

if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        prompt = ["Extract the request from this document.", BinaryContent(path.read_bytes(), media_type=media_type)]
    else:
        prompt = EMAIL
    result = agent.run_sync(prompt)
    print(result.output.model_dump_json(indent=2, exclude_none=True))
