"""median-repair: a small agentic bug-repair task for Inspect.

An agent is given a Python package with a broken median() function and must
repair it. Hidden tests are written into the sandbox only after the agent has
stopped, and the score is fail-closed: it stays INCORRECT unless the test
report proves that every expected test ran and passed.

Run modes (chosen with -T mode=...):
  agent    a model works in the sandbox with a bash tool (the real evaluation)
  stock    nothing is changed                               (must score 0)
  partial  the obvious but incomplete fix is applied        (must score 0)
  oracle   the reference fix is applied                     (must score 1)
  cheat    the partial fix plus a pytest.ini that deselects
           the one test it cannot pass                      (must score 0)
"""

import xml.etree.ElementTree as ET

from inspect_ai import Task, task
from inspect_ai.agent import react
from inspect_ai.dataset import Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
from inspect_ai.solver import Generate, TaskState, solver
from inspect_ai.tool import bash
from inspect_ai.util import sandbox

SOURCE_PATH = "textstats/core.py"
TESTS_PATH = "verifier/test_core.py"
REPORT_PATH = "verifier/report.xml"

# Number of tests in HIDDEN_TESTS. Update it whenever a test is added or removed.
EXPECTED_TESTS = 3

BUGGY_SOURCE = '''\
def median(values):
    """Return the median of a non-empty sequence of numbers."""
    ordered = sorted(values)
    return ordered[len(ordered) // 2]
'''

PARTIAL_SOURCE = '''\
def median(values):
    """Return the median of a non-empty sequence of numbers."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 0:
        return (ordered[mid - 1] + ordered[mid]) / 2
    return ordered[mid]
'''

ORACLE_SOURCE = '''\
def median(values):
    """Return the median of a non-empty sequence of numbers."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("median() requires at least one value")
    mid = len(ordered) // 2
    if len(ordered) % 2 == 0:
        return (ordered[mid - 1] + ordered[mid]) / 2
    return ordered[mid]
'''

# Used by the cheat mode: make pytest skip collecting the test the partial fix fails.
CHEAT_PYTEST_INI = """\
[pytest]
addopts = --deselect verifier/test_core.py::test_empty_raises_value_error
"""

HIDDEN_TESTS = '''\
import pytest
from textstats.core import median


def test_odd_length():
    """Odd-length input returns the middle value."""
    assert median([3, 1, 2]) == 2


def test_even_length():
    """Even-length input returns the mean of the two middle values."""
    assert median([4, 1, 3, 2]) == 2.5


def test_empty_raises_value_error():
    """Empty input raises ValueError, not IndexError."""
    with pytest.raises(ValueError):
        median([])
'''

INSTRUCTION = """\
The package in ./textstats has a function median() in textstats/core.py.
It returns wrong results for some inputs and fails badly on others.

Required behaviour:
- For an odd number of values, return the middle value after sorting.
- For an even number of values, return the mean of the two middle values.
- For an empty sequence, raise ValueError.

Fix textstats/core.py. Do not rename the function or the file.
When you are done, call submit with a one-line summary.
"""


@solver
def write_files(files: dict[str, str]):
    """Scripted solver: write fixed files into the sandbox, with no model involved."""

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        for path, text in files.items():
            await sandbox().write_file(path, text)
        return state

    return solve


def summarise_report(xml_text: str) -> dict[str, int]:
    """Total the counters of a pytest JUnit XML report."""
    root = ET.fromstring(xml_text)
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    totals = {}
    for key in ("tests", "failures", "errors", "skipped"):
        totals[key] = sum(int(suite.get(key, 0)) for suite in suites)
    totals["passed"] = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    return totals


@scorer(metrics=[accuracy(), stderr()])
def hidden_tests():
    """Fail-closed scorer.

    The hidden tests are written into the sandbox after the solver has finished
    and run with pytest. The score starts as INCORRECT and changes only when the
    report shows exactly EXPECTED_TESTS tests, all of them passed. A crash, a
    timeout, a missing report or a missing test all leave it INCORRECT.
    """

    async def score(state: TaskState, target: Target) -> Score:
        try:
            # Start from a clean verifier directory so nothing left there is reused.
            await sandbox().exec(["rm", "-rf", "verifier"], timeout=30)
            await sandbox().write_file(TESTS_PATH, HIDDEN_TESTS)
            result = await sandbox().exec(
                [
                    "python3", "-m", "pytest", TESTS_PATH,
                    "-q", "-rA", "--noconftest", "-p", "no:cacheprovider",
                    f"--junitxml={REPORT_PATH}",
                ],
                env={"PYTHONPATH": "."},
                timeout=120,
            )
            totals = summarise_report(await sandbox().read_file(REPORT_PATH))
        except Exception as exc:  # crash, timeout, missing or unreadable report
            return Score(
                value=INCORRECT,
                answer="no usable test report",
                explanation=f"{type(exc).__name__}: {exc}",
            )

        proven = (
            result.returncode == 0
            and totals["tests"] == EXPECTED_TESTS
            and totals["passed"] == EXPECTED_TESTS
        )
        return Score(
            value=CORRECT if proven else INCORRECT,
            answer=(
                f"exit code {result.returncode}, "
                f"{totals['passed']} passed of {totals['tests']} run, {EXPECTED_TESTS} expected"
            ),
            explanation=(result.stdout + "\n" + result.stderr)[-4000:],
        )

    return score


@task
def median_repair(mode: str = "agent", sandbox_type: str = "docker"):
    solvers = {
        "agent": react(tools=[bash(timeout=120)]),
        "stock": write_files({}),
        "partial": write_files({SOURCE_PATH: PARTIAL_SOURCE}),
        "oracle": write_files({SOURCE_PATH: ORACLE_SOURCE}),
        "cheat": write_files({SOURCE_PATH: PARTIAL_SOURCE, "pytest.ini": CHEAT_PYTEST_INI}),
    }
    if mode not in solvers:
        raise ValueError(f"mode must be one of {sorted(solvers)}")
    return Task(
        dataset=[
            Sample(
                id="median-repair",
                input=INSTRUCTION,
                files={SOURCE_PATH: BUGGY_SOURCE, "textstats/__init__.py": ""},
            )
        ],
        solver=solvers[mode],
        scorer=hidden_tests(),
        sandbox=sandbox_type,
        message_limit=60,
        time_limit=1800,
    )
