import os

# Agents are built at import time, so pick the offline model before importing lessons.
os.environ["MODEL"] = "test"
