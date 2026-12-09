An agent that runs isn't necessarily an agent that works. This part measures one: the on-call
assistant from the PydanticAI lessons, the last stage of the pipeline.

- **Observing an agent** records every run as an OpenTelemetry trace: the prompt, the model's
  reasoning, each tool call and result, retries, the answer, and the cost in time, tokens and
  money.
- **From failures to pass rates** builds the evaluation on those traces:
  - a dataset of representative requests
  - reading every trace and noting what went wrong
  - a failure taxonomy
  - PASS/FAIL criteria, applied by an LLM judge that is itself checked against a person's labels
  - pass rates, which then decide what to change in the agent
- **Related work** maps the tools, open source and commercial, and the research behind the
  method, including how to evaluate whether an agent serves its users over a whole
  conversation.

All the numbers in this part come from real runs of a small local model. They are low, and the
point is how to find out why.
