"""Tests for the sl-* scripts, run against a fake `systemslab` CLI.

    python3 -m unittest discover -s plugins/systemslab/skills/systemslab/scripts -p 'test_*.py'

The fake CLI answers from a JSON file (FAKE_STATE) and appends every call to
FAKE_LOG, so each test can set server state and check what was invoked.
`sl-preflight` needs the real `systemslab evaluate` and is skipped without it.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

FAKE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    args = sys.argv[1:]
    if args[:1] == ["--systemslab-url"]:
        args = args[2:]
    with open(os.environ["FAKE_LOG"], "a") as fh:
        fh.write(json.dumps(sys.argv[1:]) + "\\n")
    state = json.load(open(os.environ["FAKE_STATE"]))
    def flag(name):
        return args[args.index(name) + 1] if name in args else None
    if args[:2] == ["context", "new"]:
        print("11111111-1111-1111-1111-111111111111")
    elif args[:2] == ["artifact", "upload"]:
        print("22222222-2222-2222-2222-222222222222")
    elif args[:1] == ["submit"]:
        n = state.setdefault("submits", 0) + 1
        state["submits"] = n
        json.dump(state, open(os.environ["FAKE_STATE"], "w"))
        print("%08d-0000-0000-0000-000000000000" % n)
    elif args[:1] == ["api"]:
        import time
        time.sleep(state.get("api_delay", 0))
        path = args[1]
        kind, ident = path.split("/")[3], path.split("/")[4]
        obj = state.get(kind, {}).get(ident)
        if obj is None:
            print("400 Bad Request", file=sys.stderr)
            sys.exit(1)
        print(json.dumps(obj))
    elif args[:1] == ["logs"]:
        exp = flag("--experiment")
        if flag("--source") != "stdout":
            # without --source stdout, stderr lines come back too
            print(state.get("trace", {}).get(exp, ""))
        print(state.get("logs", {}).get(exp, ""))
        if exp in state.get("log_errors", {}):
            print(state["log_errors"][exp], file=sys.stderr)
    elif args[:1] == ["queue"]:
        print("\\n".join(state.get("queue", [])))
    elif args[:2] == ["artifact", "download-all"]:
        os.makedirs(os.path.join(flag("-o"), args[2]), exist_ok=True)
    else:
        print("unexpected: %s" % args, file=sys.stderr)
        sys.exit(1)
''')


def exp(state, jobs=None):
    return {"state": state, "name": "e",
            "jobs": [{"name": k, "state": v} for k, v in (jobs or {"j": "complete"}).items()]}


class ScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        cli = os.path.join(bindir, "systemslab")
        with open(cli, "w") as fh:
            fh.write(FAKE)
        os.chmod(cli, 0o755)
        self.log = os.path.join(self.tmp, "log")
        self.state_path = os.path.join(self.tmp, "state.json")
        self.env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"],
                        FAKE_LOG=self.log, FAKE_STATE=self.state_path,
                        SYSTEMSLAB_URL="http://lab.example.test")
        self.set_state({})

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def set_state(self, state):
        with open(self.state_path, "w") as fh:
            json.dump(state, fh)

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, os.path.join(HERE, name)] + list(args),
                              env=self.env, cwd=self.tmp, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def raw_calls(self):
        with open(self.log) as fh:
            return [json.loads(line) for line in fh]

    def calls(self):
        """Calls with any leading --systemslab-url URL removed."""
        return [c[2:] if c[:1] == ["--systemslab-url"] else c for c in self.raw_calls()]


class WaitTest(ScriptTest):
    def test_success_exits_zero(self):
        self.set_state({"experiment": {"a": exp("success")}})
        self.assertEqual(self.run_script("sl-wait", "a").returncode, 0)

    def test_any_failure_exits_one(self):
        self.set_state({"experiment": {"a": exp("success"), "b": exp("failure", {"j": "failed"})}})
        r = self.run_script("sl-wait", "a", "b")
        self.assertEqual(r.returncode, 1)
        self.assertIn("b: ended failure", r.stdout)

    def test_budget_exits_three_and_reports_queue_position(self):
        self.set_state({"experiment": {"a": exp("pending", {"j": "unscheduled"})},
                        "queue": ["x", "a"]})
        r = self.run_script("sl-wait", "a", "--budget", "0", "--interval", "1")
        self.assertEqual(r.returncode, 3)
        self.assertIn("position 2 of 2", r.stdout)

    def test_unknown_id_exits_two(self):
        r = self.run_script("sl-wait", "nope", "--budget", "0", "--interval", "1")
        self.assertEqual(r.returncode, 2)

    def test_budget_checked_between_experiments(self):
        # Each fetch takes 1 s and the budget is 5 s: the first pass takes
        # about 4 s, so the script must stop early in the second pass instead
        # of finishing it.
        ids = ["e%d" % i for i in range(4)]
        self.set_state({"experiment": {i: exp("running", {"j": "running"}) for i in ids},
                        "api_delay": 1})
        r = self.run_script("sl-wait", *ids, "--budget", "5", "--interval", "0")
        self.assertEqual(r.returncode, 3)
        fetches = [c for c in self.calls() if c[:1] == ["api"]]
        self.assertLess(len(fetches), 2 * len(ids) - 1, fetches)

    def test_id_given_twice_is_watched_once(self):
        self.set_state({"experiment": {"a": exp("success")},
                        "context": {"c": {"experiments": [{"experiment_id": "a"}]}}})
        r = self.run_script("sl-wait", "a", "--context", "c", "--budget", "30")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_empty_state_is_not_terminal(self):
        self.set_state({"experiment": {"a": {"name": "e", "jobs": []}}})
        r = self.run_script("sl-wait", "a", "--budget", "0", "--interval", "1")
        self.assertEqual(r.returncode, 3)


class StudyTest(ScriptTest):
    def new_study(self):
        desc = os.path.join(self.tmp, "desc.md")
        with open(desc, "w") as fh:
            fh.write("Question: does b beat a? Varies: ARM. Baseline: a. Prediction: b within 2%.\n")
        arms = os.path.join(self.tmp, "arms.json")
        with open(arms, "w") as fh:
            json.dump([{"label": "a", "ARM": "a"}, {"label": "a2", "ARM": "a"},
                       {"label": "b", "ARM": "b"}], fh)
        r = self.run_script("sl-study", "new", "s", "--name", "t", "--description-file", desc)
        self.assertEqual(r.returncode, 0, r.stderr)
        return arms

    def ledger(self):
        with open(os.path.join(self.tmp, "s", "submitted.tsv")) as fh:
            return [line.rstrip("\n").split("\t") for line in fh][1:]

    def test_submit_writes_ledger_and_params(self):
        arms = self.new_study()
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms,
                            "--reps", "2", "--seed", "7", "-p", "src=x.tgz")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = self.ledger()
        self.assertEqual(len(rows), 6)
        self.assertEqual(sorted(r[1] for r in rows[:3]), ["a", "a2", "b"])
        submits = [c for c in self.calls() if c[0] == "submit"]
        self.assertIn("src=x.tgz", submits[0])
        self.assertIn("--context", submits[0])

    def test_resubmit_refused_and_skip_done_resumes(self):
        arms = self.new_study()
        self.run_script("sl-study", "submit", "s", "spec.toml", arms, "--seed", "7")
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms, "--seed", "7")
        self.assertEqual(r.returncode, 2)
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms, "--seed", "7",
                            "--reps", "2", "--skip-done")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.ledger()), 6)

    def test_rotate_order(self):
        arms = self.new_study()
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms,
                            "--reps", "3", "--order", "rotate")
        self.assertEqual(r.returncode, 0, r.stderr)
        labels = [row[1] for row in self.ledger()]
        self.assertEqual(labels, ["a", "a2", "b", "a2", "b", "a", "b", "a", "a2"])

    def test_shuffle_is_seeded_and_varies(self):
        arms = self.new_study()
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms,
                            "--reps", "4", "--seed", "7")
        self.assertEqual(r.returncode, 0, r.stderr)
        labels = [row[1] for row in self.ledger()]
        orders = {tuple(labels[i:i + 3]) for i in range(0, 12, 3)}
        self.assertGreater(len(orders), 1)
        for i in range(0, 12, 3):
            self.assertEqual(sorted(labels[i:i + 3]), ["a", "a2", "b"])

    def test_commands_pinned_to_study_url(self):
        arms = self.new_study()
        del self.env["SYSTEMSLAB_URL"]
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms)
        self.assertEqual(r.returncode, 0, r.stderr)
        submits = [c for c in self.raw_calls() if "submit" in c]
        self.assertTrue(submits)
        for c in submits:
            self.assertEqual(c[:2], ["--systemslab-url", "http://lab.example.test"])

    def test_new_without_url_refused(self):
        desc = os.path.join(self.tmp, "d.md")
        with open(desc, "w") as fh:
            fh.write("Question: does b beat a? Varies: ARM. Baseline: a. Prediction: b +2%.\n")
        del self.env["SYSTEMSLAB_URL"]
        r = self.run_script("sl-study", "new", "s", "--name", "t", "--description-file", desc)
        self.assertEqual(r.returncode, 2)
        self.assertIn("set SYSTEMSLAB_URL", r.stderr)

    def test_other_instance_refused(self):
        arms = self.new_study()
        self.env["SYSTEMSLAB_URL"] = "http://elsewhere.example.test"
        r = self.run_script("sl-study", "submit", "s", "spec.toml", arms)
        self.assertEqual(r.returncode, 2)
        self.assertIn("created on", r.stderr)

    def test_collect_pinned_to_study_url(self):
        self.new_study()
        del self.env["SYSTEMSLAB_URL"]
        with open(os.path.join(self.tmp, "s", "submitted.tsv"), "w") as fh:
            fh.write("rep\tlabel\texperiment\tparams\n0\ta\tx\t\n")
        self.set_state({"experiment": {"x": exp("success")}, "logs": {"x": "RESULT v=1"}})
        r = self.run_script("sl-collect", "--study", "s")
        self.assertEqual(r.returncode, 0, r.stderr)
        calls = self.raw_calls()
        self.assertTrue(any("logs" in c or "api" in c for c in calls), calls)
        for c in calls:
            self.assertEqual(c[:2], ["--systemslab-url", "http://lab.example.test"], c)

    def test_collect_corrupt_study_json_exits_two(self):
        self.new_study()
        for text in ("{", "null"):
            with open(os.path.join(self.tmp, "s", "study.json"), "w") as fh:
                fh.write(text)
            r = self.run_script("sl-collect", "--study", "s")
            self.assertEqual(r.returncode, 2, text + r.stderr)

    def test_empty_description_refused(self):
        desc = os.path.join(self.tmp, "d.md")
        with open(desc, "w") as fh:
            fh.write("tbd\n")
        r = self.run_script("sl-study", "new", "s", "--name", "t", "--description-file", desc)
        self.assertEqual(r.returncode, 2)


class CollectTest(ScriptTest):
    def test_floor_and_verdict(self):
        rows = ["rep\tlabel\texperiment\tparams"]
        logs, exps = {}, {}
        values = {"a": [100, 101, 99], "a2": [100.5, 100, 101], "b": [110, 111, 109]}
        n = 0
        for label, vals in values.items():
            for rep, v in enumerate(vals):
                n += 1
                eid = f"e{n}"
                rows.append(f"{rep}\t{label}\t{eid}\t{{}}")
                exps[eid] = exp("success")
                logs[eid] = f"client | RESULT tput={v} note='two words'"
        rows.append("0\tb\tef\t{}")
        exps["ef"] = exp("failure", {"j": "failed"})
        logs["ef"] = "client | RESULT tput=1"
        os.makedirs(os.path.join(self.tmp, "s"))
        with open(os.path.join(self.tmp, "s", "submitted.tsv"), "w") as fh:
            fh.write("\n".join(rows) + "\n")
        self.set_state({"experiment": exps, "logs": logs})
        r = self.run_script("sl-collect", "--study", "s", "--metric", "tput",
                            "--baseline", "a", "--control", "a2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("A-vs-A floor (a2 vs a): 0.50%", r.stdout)
        self.assertIn("b / a: 1.1000 (+10.00%)  outside floor", r.stdout)
        self.assertIn("state failure", r.stdout)
        with open(os.path.join(self.tmp, "s", "results.tsv")) as fh:
            body = fh.read()
        self.assertIn("two words", body)
        self.assertNotIn("\tef\t", body)

    def study_with(self, values, extra_state=None):
        rows = ["rep\tlabel\texperiment\tparams"]
        logs, exps, n = {}, {}, 0
        for label, vals in values.items():
            for rep, v in enumerate(vals):
                n += 1
                eid = f"e{n}"
                rows.append(f"{rep}\t{label}\t{eid}\t{{}}")
                exps[eid] = exp("success")
                logs[eid] = f"client | RESULT tput={v}"
        os.makedirs(os.path.join(self.tmp, "s"), exist_ok=True)
        with open(os.path.join(self.tmp, "s", "submitted.tsv"), "w") as fh:
            fh.write("\n".join(rows) + "\n")
        state = {"experiment": exps, "logs": logs}
        state.update(extra_state or {})
        self.set_state(state)

    def test_within_floor(self):
        self.study_with({"a": [100, 100, 100], "a2": [105, 105, 105], "b": [103, 103, 103]})
        r = self.run_script("sl-collect", "--study", "s", "--metric", "tput",
                            "--baseline", "a", "--control", "a2")
        self.assertIn("b / a: 1.0300 (+3.00%)  within floor", r.stdout)

    def test_stderr_result_lines_not_counted(self):
        self.study_with({"a": [100]}, {"trace": {"e1": "client | RESULT tput=999"}})
        r = self.run_script("sl-collect", "--study", "s", "--metric", "tput")
        self.assertIn("a\t1\t100", r.stdout)

    def test_log_fetch_error_is_reported(self):
        self.study_with({"a": [100]}, {"log_errors": {"e1": "error: job client: 502"}})
        r = self.run_script("sl-collect", "--study", "s", "--metric", "tput")
        self.assertIn("logs fetch failed", r.stdout)
        self.assertNotIn("no RESULT line", r.stdout)

    def test_group_by_result_key(self):
        self.set_state({"experiment": {"e1": exp("success")},
                        "logs": {"e1": "w | RESULT arm=a tput=10\nw | RESULT arm=b tput=20\n"
                                       "w | RESULT arm=a tput=12"}})
        r = self.run_script("sl-collect", "e1", "--metric", "tput", "--group-by", "arm",
                            "--baseline", "a", "--out", "o")
        self.assertIn("a\t2\t11", r.stdout)
        self.assertIn("b / a: 1.8182", r.stdout)

    def test_missing_result_line_is_not_zero(self):
        self.set_state({"experiment": {"e1": exp("success")}, "logs": {"e1": "j | done"}})
        r = self.run_script("sl-collect", "e1", "--metric", "tput", "--out", "o")
        self.assertIn("no RESULT line", r.stdout)
        self.assertIn("\t0\t-", r.stdout)


@unittest.skipUnless(shutil.which("systemslab"), "needs the systemslab CLI for evaluate")
class PreflightTest(unittest.TestCase):
    def test_finds_planted_defects(self):
        spec = textwrap.dedent('''\
            name = "t"
            [[jobs]]
            name = "server"
            tags = ["host:x"]
            [[jobs.steps]]
            uses = "systemslab/shell"
            run = "echo ${{X}} {TYPO}; if then"
            [[jobs.steps]]
            uses = "systemslab/barrier"
            name = "ready"
            [[jobs]]
            name = "client"
            tags = ["host:x"]
            [[jobs.steps]]
            uses = "systemslab/barrier"
            name = "redy"
            [[jobs.steps]]
            uses = "systemslab/upload-artifact"
            path = "out.tgz"
            name = "results"
            ''')
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as fh:
            fh.write(spec)
        try:
            r = subprocess.run([sys.executable, os.path.join(HERE, "sl-preflight"), fh.name],
                               text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            os.unlink(fh.name)
        self.assertEqual(r.returncode, 1)
        for needle in ("bash -n", "barrier `ready` is used only", "all require `host:x`",
                       "renames the artifact", "`{{` reaches", "`{TYPO}` left"):
            self.assertIn(needle, r.stdout)


class PreflightCasesTest(unittest.TestCase):
    def preflight(self, spec):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as fh:
            fh.write(textwrap.dedent(spec))
        try:
            return subprocess.run([sys.executable, os.path.join(HERE, "sl-preflight"), fh.name],
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            os.unlink(fh.name)

    @unittest.skipUnless(shutil.which("systemslab"), "needs the systemslab CLI for evaluate")
    def test_no_false_errors(self):
        r = self.preflight('''\
            name = "t"
            [[jobs]]
            name = "w"
            replicate = 2
            tags = ["x86_64"]
            [[jobs.steps]]
            uses = "systemslab/shell"
            shell = "python3"
            run = "print('hi')"
            [[jobs.steps]]
            uses = "systemslab/barrier"
            name = "all-ready"
            timeout = 60
            [[jobs]]
            name = "other"
            [[jobs.steps]]
            uses = "systemslab/shell"
            run = "true"
            ''')
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("error:", r.stdout)

    @unittest.skipUnless(shutil.which("systemslab"), "needs the systemslab CLI for evaluate")
    def test_host_tag_shared_across_different_tag_sets(self):
        r = self.preflight('''\
            name = "t"
            [[jobs]]
            name = "a"
            tags = ["host:x"]
            [[jobs.steps]]
            uses = "systemslab/shell"
            run = "true"
            [[jobs]]
            name = "b"
            tags = ["host:x", "nvme"]
            [[jobs.steps]]
            uses = "systemslab/shell"
            run = "true"
            ''')
        self.assertEqual(r.returncode, 1)
        self.assertIn("all require `host:x`", r.stdout)


if __name__ == "__main__":
    unittest.main()
