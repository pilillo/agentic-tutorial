This part sets up each project and runs a first agent. Each project is independent, so set up
only the ones you want to try:

- **PydanticAI** needs only Python and uv. Its quick start has a working agent in five minutes,
  and is the fastest way in if you are new to agents.
- **LangGraph** needs the same. Its first lesson needs no model at all.
- **Flink Agents** also needs a JDK, because the lessons run real Flink jobs on a local
  MiniCluster. Its README also covers the full log-triage application, Kafka and Kubernetes,
  which you can skip until the later lessons.

Every project's tests run without a model. Run them right after installing: if they pass, the
setup works.
