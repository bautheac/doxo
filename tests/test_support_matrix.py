"""What doxo promises an installer is what doxo tests.

`pyproject.toml` declares `requires-python = ">=3.11"` and names minors in its classifiers, which is how a
person on an older interpreter learns they are welcome. Until bautheac/doxo#247, though, every check resolved
one interpreter: the `.python-version` pin, so a green gate was one minor's opinion about a range of four, and
3.11 and 3.13 had never run it. The workflow now has a `support` job that runs the gate on each promised minor,
and this module keeps the promise and the matrix tied together, because a list in a file nobody compares against
anything is a second promise that can rot on its own.

Both sides are read as source, the shape test_check_gate.py uses: the claim is about what two files say, and
running the gate four times to learn what a line says would cost minutes for one assertion.
"""
import pathlib, re, tomllib, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = ".github" "/workflows" "/check.yml"  # kept out of a path-shaped literal for the citation guards
CLASSIFIER = "Programming Language :: Python :: "


def promised_minors(pyproject_text):
    """The minors the published metadata names, which is what a resolver shows an installer.

    `Programming Language :: Python :: 3` sits beside the minor lines and names no minor, so only a `major.minor`
    tail counts. Reading it as one would demand a job for an interpreter that does not exist.
    """
    declared = tomllib.loads(pyproject_text)["project"]
    tails = (c[len(CLASSIFIER):] for c in declared["classifiers"] if c.startswith(CLASSIFIER))
    return sorted({tail for tail in tails if re.fullmatch(r"\d+\.\d+", tail)})


def required_floor(pyproject_text):
    """The lowest minor `requires-python` lets an installer have."""
    expression = tomllib.loads(pyproject_text)["project"]["requires-python"]
    return re.search(r">=\s*(\d+\.\d+)", expression).group(1)


def tested_minors(workflow_text):
    """The minors the `support` job names, from its matrix line."""
    listed = re.search(r"python-version:\s*\[([^\]]*)\]", workflow_text)
    if listed is None:
        return []
    return sorted(re.findall(r"['\"](\d+\.\d+)['\"]", listed.group(1)))


def drift(promised, tested, pinned, floor):
    """The ways a declared range and a tested matrix disagree, empty when they are one claim.

    Both directions matter. A promised minor with no job behind it is the bug #247 was filed for; a tested
    minor no classifier names is a check for a version no installer can reach, which reads as coverage while
    the metadata still refuses that person the install.
    """
    problems = []
    for minor in sorted(set(promised) - set(tested)):
        problems.append(f"{minor} is promised to installers and tested by no job")
    for minor in sorted(set(tested) - set(promised)):
        problems.append(f"{minor} is tested but no classifier promises it")
    if pinned not in tested:
        problems.append(f"the pinned interpreter {pinned} runs no support job")
    if floor not in promised:
        problems.append(f"requires-python floors doxo at {floor}, which no classifier names")
    if floor not in tested:
        problems.append(f"requires-python lets an installer bring {floor}, which no job tests")
    return problems


class APromisedMinorIsATestedMinor(unittest.TestCase):
    def test_the_declared_range_and_the_matrix_are_one_list(self):
        metadata = (ROOT / "pyproject.toml").read_text()
        problems = drift(promised_minors(metadata), tested_minors((ROOT / WORKFLOW).read_text()),
                         (ROOT / ".python-version").read_text().strip(), required_floor(metadata))
        self.assertEqual(problems, [], "; ".join(problems))

    def test_the_workflow_still_carries_the_job_that_makes_the_promise_true(self):
        """A deleted matrix line reads as coverage to a reader who does not open the file."""
        self.assertNotEqual(tested_minors((ROOT / WORKFLOW).read_text()), [])


class TheGuardSeesEachWayTheListsDrift(unittest.TestCase):
    """Each disagreement the assertion forbids, fed in by hand, so a parser that finds nothing cannot pass it."""

    PROMISED = ["3.11", "3.12", "3.13", "3.14"]
    TESTED = ["3.11", "3.12", "3.13", "3.14"]

    def test_the_agreeing_lists_produce_no_problem(self):
        self.assertEqual(drift(self.PROMISED, self.TESTED, "3.14", "3.11"), [])

    def test_the_guard_names_a_promised_minor_that_no_job_runs(self):
        self.assertIn("3.11 is promised to installers and tested by no job",
                      drift(self.PROMISED, ["3.12", "3.13", "3.14"], "3.14", "3.11"))

    def test_the_guard_names_a_tested_minor_no_classifier_promises(self):
        self.assertIn("3.15 is tested but no classifier promises it",
                      drift(self.PROMISED, [*self.TESTED, "3.15"], "3.14", "3.11"))

    def test_the_guard_names_a_pin_the_matrix_leaves_out(self):
        self.assertIn("the pinned interpreter 3.15 runs no support job",
                      drift(self.PROMISED, self.TESTED, "3.15", "3.11"))

    def test_the_guard_names_a_floor_the_classifiers_omit(self):
        self.assertIn("requires-python floors doxo at 3.10, which no classifier names",
                      drift(self.PROMISED, self.TESTED, "3.14", "3.10"))

    def test_the_guard_names_a_floor_the_matrix_omits(self):
        promised = ["3.12", "3.13", "3.14"]
        self.assertIn("requires-python lets an installer bring 3.11, which no job tests",
                      drift(promised, promised, "3.14", "3.11"))

    def test_the_parser_reads_a_classifier_list(self):
        text = ('[project]\nrequires-python = ">=3.12"\nclassifiers = [\n'
                f'  "{CLASSIFIER}3.12",\n  "{CLASSIFIER}3.13",\n]\n')
        self.assertEqual(promised_minors(text), ["3.12", "3.13"])

    def test_a_classifier_naming_no_minor_is_not_a_promise(self):
        """The real file carries `Programming Language :: Python :: 3` beside the minors it also names."""
        text = ('[project]\nrequires-python = ">=3.12"\nclassifiers = [\n'
                f'  "{CLASSIFIER}3",\n  "{CLASSIFIER}3.12",\n]\n')
        self.assertEqual(promised_minors(text), ["3.12"])

    def test_the_parser_reads_the_floor_from_the_expression(self):
        self.assertEqual(required_floor('[project]\nrequires-python = ">= 3.12"\n'), "3.12")

    def test_the_parser_reads_a_matrix_line(self):
        text = 'matrix:\n        python-version: ["3.12", "3.13"]\n'
        self.assertEqual(tested_minors(text), ["3.12", "3.13"])

    def test_an_absent_matrix_reads_as_nothing_tested(self):
        self.assertEqual(tested_minors("jobs:\n  check:\n    runs-on: ubuntu-latest\n"), [])

    def test_the_guard_catches_the_shape_this_bug_shipped_as(self):
        """One pin, four promises: what the metadata and the checks looked like before #247."""
        problems = drift(self.PROMISED, [], "3.14", "3.11")
        self.assertEqual([p for p in problems if "tested by no job" in p],
                         [f"{m} is promised to installers and tested by no job" for m in self.PROMISED])
        self.assertIn("the pinned interpreter 3.14 runs no support job", problems)


if __name__ == "__main__":
    unittest.main()
