# Agents sprint trainer

A single-page study tool for the book: practice questions on every part of it, with the answer's
source one click away.

**Open [`index.html`](index.html) in a browser.** It is one self-contained file with no build
step to use it and no server.

## How it works

- **A start menu.** The page opens on a menu: review what's due, a mixed sprint, the mock exam,
  or one topic (your weakest is preselected). **Menu** returns to it from a sprint or a result.
- **10-question sprints**, about 5 minutes each, in **focus mode**: only the question is on screen.
  Press `Esc` to see the whole page.
- **An explanation for every answer**, with a link to the chapter and section it comes from.
- **Spaced repetition.** Questions you get right come back after 1, 3, 7, 16 and 35 days. Misses
  come back at the end of the sprint and stay in "due today". If you got one right by luck, press
  **I guessed**.
- **Mock exam.** 60 questions in 90 minutes, spread evenly over the topics, with no feedback until
  the end. Then a score per topic and a review of every question you missed. There is no official
  exam for this material: treat 75% as "I could explain these choices to a colleague".
- **Mastery per topic.** Click a topic to drill only that topic.
- **Cheat sheets.** One card per topic, listing the chapters and lessons that teach it.
- **Keyboard friendly.** `1`–`4` to answer, `Enter` for the next question.
- Progress is saved in your browser only (localStorage).

## The questions

252 questions across 16 topics, in the book's order: the agent loop, context, whether you need an
agent, tools and approval, multi-agent patterns, deployment patterns, stateless and stateful
agents, PydanticAI, LangGraph, Flink Agents, memory and retrieval, untrusted input, change and
replay, failures/time/cost, evaluation, and the framework and platform landscape.

Each topic is a file in [`questions/`](questions/):

```json
{
  "id": "loop",
  "name": "The agent loop",
  "sheet": ["one-line fact for the cheat sheet, HTML allowed", "..."],
  "questions": [
    ["question", ["correct", "wrong", "wrong", "wrong"], "explanation", "docs/agent-harness.md#heading-anchor"]
  ]
}
```

The first option is the correct one; the options are shuffled when shown. The last field is the
page and section the answer comes from, as a path from the repository root and a GitHub heading
anchor.

## Editing

```bash
python3 trainer/build.py          # validate the questions and rewrite index.html
python3 trainer/build.py --check  # validate, and fail if index.html is out of date
```

The build fails if:

- a question's page or heading doesn't exist (so renaming a section can't leave a dead link);
- a question doesn't have four distinct options;
- the correct option is the longest one in more than 30% of questions. With four options, chance
  is about 25%. Past that, "pick the longest answer" starts to pay, and the quiz teaches guessing
  instead of the material. Keep right answers short and wrong answers specific.

Edit `template.html` for the page itself; `index.html` is generated.

The links point at the repository on GitHub (`SRC` in `template.html`), so they work for anyone
who can read the repository.
