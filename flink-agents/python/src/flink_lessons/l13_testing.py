"""Lesson 13: testing. Unit-test actions with a fake context; run the job with a fake model.

Two levels (the unit level is in tests/test_lessons.py):
- unit: call an action function with a fake RunnerContext and check the events it sent.
  Milliseconds, no Flink.
- end to end: run the real job on the MiniCluster with a scripted chat model
  (flink_lessons.testing.ScriptedModel). To the runtime it is a model like any other, so the
  whole graph runs (resources, prompt, events, built-in chat action) with no model server.

Here lesson 2's agent runs unchanged, with LESSON_MODEL=scripted.

Run:  uv run python -m flink_lessons.l13_testing
"""

import os

from flink_lessons.common import records, run


def main() -> None:
    os.environ["LESSON_MODEL"] = "scripted"  # read by common.chat_setup() when the plan is built
    from flink_lessons.l02_chat_models_and_prompts import ExplainAgent

    for output in sorted(run(ExplainAgent(), records()), key=lambda o: o["id"]):
        print(output)


if __name__ == "__main__":
    from flink_lessons.l13_testing import main

    main()
