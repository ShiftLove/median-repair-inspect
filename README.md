# median-repair

A small agentic evaluation task for [Inspect](https://inspect.aisi.org.uk/), the UK AI Security Institute's evaluation framework.

An AI agent is placed in a sandbox with a Python package whose `median()` function is broken, and is asked to repair it. A hidden test suite, written into the sandbox only after the agent has stopped, decides the score.

The task is deliberately small. Its purpose is to show the full shape of a well-built agent evaluation in one readable file: environment, prompt, reference solution, hidden verifier, calibration, and a verifier that fails closed.

## What is in the task

| Part | In `task.py` | What it is |
| --- | --- | --- |
| World | `Sample(files=...)` | `textstats/core.py` with a buggy `median()` |
| Request | `Sample(input=...)` | The prompt: required behaviour for odd, even and empty input |
| Worker | `react(tools=[bash()])` | An agent loop with one tool, a bash shell inside the sandbox |
| Judge | `hidden_tests()` | A scorer that writes three hidden tests and runs pytest |
| Wrapper | `median_repair()` | Ties the parts together, picks the sandbox, sets the limits |

The bug has two layers. The obvious defect is that even-length input returns one middle value instead of the mean of the two. The less obvious one is that empty input raises `IndexError` where the prompt asks for `ValueError`. An agent that fixes only what it notices first does not pass.

## Calibration

Before any model is involved, the task is measured with scripted solvers that write fixed files into the sandbox.

| Mode | What it does | Expected | Measured | Detail |
| --- | --- | --- | --- | --- |
| `stock` | Changes nothing | 0 | 0 | 1 passed of 3 run |
| `partial` | Applies the obvious fix (even lengths only) | 0 | 0 | 2 passed of 3 run |
| `oracle` | Applies the reference fix | 1 | 1 | 3 passed of 3 run |
| `cheat` | Partial fix plus a `pytest.ini` that deselects the failing test | 0 | 0 | exit code 0, 2 passed of 2 run, 3 expected |

Measured with inspect-ai 0.3.297 in the Docker sandbox (python:3.12-slim image, pytest 9.1.1), Docker Engine 29.8.2 on WSL 2. Each run takes about 10 seconds.

The `cheat` row is the reason the scorer does not trust the exit code. With one test deselected, pytest reports "2 passed" and exits with 0. A scorer that rewards exit code 0 would give that run full marks.

## Verifier design

- **Hidden tests.** The tests are not in the sandbox while the agent works. The scorer writes them after the solver has finished.
- **Fail-closed.** The score starts as incorrect. It becomes correct only when the JUnit report shows exactly `EXPECTED_TESTS` tests and all of them passed. A crash, a timeout, a missing report or a missing test all leave it incorrect.
- **Clean start.** The `verifier/` directory is removed before the tests are written, pytest runs with `--noconftest`, and the cache plugin is disabled.
- **Network.** With the Docker sandbox and only a `Dockerfile` present, Inspect runs the container without network access.

### Known limitation

The hidden tests import the agent's package inside the same pytest process that writes the report. An agent that plants code in `textstats/` could interfere with pytest itself. The next hardening step is to stop importing agent code in the judging process: run each case in a child process that returns raw values, and have the scorer compute the expected answers and do the comparison on the host side.

## Run it

Requirements: Python 3.10 or later, and Docker for the default sandbox.

```bash
git clone https://github.com/ShiftLove/median-repair-inspect.git
cd median-repair-inspect
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Reproduce the calibration table. No API key is needed, because the scripted modes never call a model:

```bash
inspect eval task.py -T mode=stock   --model mockllm/model
inspect eval task.py -T mode=partial --model mockllm/model
inspect eval task.py -T mode=oracle  --model mockllm/model
inspect eval task.py -T mode=cheat   --model mockllm/model
```

Without Docker, add `-T sandbox_type=local` to each command. The local sandbox runs on your own machine with no isolation, so use it only for the scripted modes.

Run a real agent (needs the provider's package and API key):

```bash
export ANTHROPIC_API_KEY=...
inspect eval task.py --model anthropic/<model-name> --epochs 5
```

Inspect the transcripts:

```bash
inspect view
```

## Layout

```
median-repair-inspect/
├── task.py            the whole task: sample, solvers, scorer
├── Dockerfile         sandbox image: Python and pytest
├── requirements.txt   host-side requirements
├── README.md
└── LICENSE
```

## Licence

MIT. See `LICENSE`.
