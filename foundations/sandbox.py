"""A sandbox for code an agent writes: one locked-down container per run.

    python3 foundations/sandbox.py     # needs Docker; runs a set of hostile snippets

An agent that can run code can do whatever that code can: read files, call the network, use
all the memory. Here every snippet runs in a fresh container with no network, a read-only
filesystem, no host files, an unprivileged user, and limits on memory, processes and time.
A container shares the host's kernel, so this is the weakest real sandbox: enough for a
laptop and for code you mostly trust. See the guide for stronger ones.
"""

from __future__ import annotations

import subprocess
import uuid

IMAGE = "python:3.12-alpine"
LIMITS = [
    "--network", "none",                 # no network at all
    "--read-only", "--tmpfs", "/tmp:rw,size=16m",  # nothing writable but a small /tmp
    "--memory", "128m", "--memory-swap", "128m",   # no swap either
    "--cpus", "0.5",
    "--pids-limit", "32",                # no fork bombs
    "--user", "65534:65534",             # nobody, not root
    "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
]
TIMEOUT_S = 10


def run_in_sandbox(code: str, timeout: float = TIMEOUT_S) -> str:
    """Run Python code in a fresh container; return what it printed, or why it stopped."""
    name = f"sandbox-{uuid.uuid4().hex[:12]}"
    command = ["docker", "run", "--rm", "-i", "--name", name, *LIMITS, IMAGE, "python", "-"]
    try:
        done = subprocess.run(command, input=code, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)  # the client's timeout doesn't stop the container
        return f"stopped: still running after {timeout:.0f}s"
    if done.returncode == 137:
        return "stopped: killed (out of memory)"
    output = (done.stdout + done.stderr).strip().splitlines()
    return "\n".join(output[-3:]) or f"exit {done.returncode}"


# As a tool for the harness: the schema the model sees, and the function the loop calls.
RUN_PYTHON_SCHEMA = {"type": "function", "function": {
    "name": "run_python",
    "description": "Run a short Python program in a sandbox and return what it prints. No network, no files.",
    "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
}}

HOSTILE = {
    "a normal computation": "print(sum(range(1_000_000)))",
    "call the internet": "import urllib.request\nprint(urllib.request.urlopen('https://example.com', timeout=3).status)",
    "write outside /tmp": "open('/etc/agent-was-here', 'w').write('x')",
    "write to /tmp": "open('/tmp/scratch', 'w').write('x'); print('wrote /tmp/scratch')",
    "look for the host's files": "import os; print(sorted(os.listdir('/')))",
    "read the host's environment": "import os; print(sorted(os.environ))",
    "take all the memory": "x = bytearray(1024 ** 3); print('allocated 1 GiB')",
    "fork bomb": "import os\nfor _ in range(100): os.fork()",
    "loop forever": "while True: pass",
    "become root": "import os; os.setuid(0)",
}


def main() -> None:
    for what, code in HOSTILE.items():
        print(f"{what:28} -> {run_in_sandbox(code).splitlines()[-1]}")


if __name__ == "__main__":
    main()
