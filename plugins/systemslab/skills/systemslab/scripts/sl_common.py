"""Shared helpers for the sl-* scripts: run the systemslab CLI, read JSON.

Python 3.9 compatible, standard library only. Every helper goes through the
`systemslab` CLI, so authentication and `--systemslab-url` handling are the
CLI's.
"""

import json
import os
import subprocess
import sys

TERMINAL = {"success", "failure", "error", "cancelled", "timeout"}


class CliError(RuntimeError):
    pass


# When set, every command gets `--systemslab-url <URL_OVERRIDE>`, so the
# instance does not depend on the environment or the working directory.
URL_OVERRIDE = None


def instance_url():
    """The instance the CLI will use, if it is known without asking the CLI.

    This is URL_OVERRIDE, else SYSTEMSLAB_URL. When both are empty the CLI
    falls back to a config file (`.config/systemslab.toml` in the working
    directory or a parent, the user config, `/etc/systemslab/`) or a local
    server, which this module cannot see; the result is then "".
    """
    return URL_OVERRIDE or os.environ.get("SYSTEMSLAB_URL", "")


def announce_instance(prog):
    url = instance_url() or ("(not set: the CLI falls back to its config files; "
                             "set SYSTEMSLAB_URL to be sure)")
    print(f"{prog}: SystemsLab instance {url}", file=sys.stderr)


def pin_study_instance(study, prog):
    """Send every later command to the instance a study's study.json records.

    Refuses when SYSTEMSLAB_URL names a different instance, so a later
    session cannot read or add to the study on the wrong one.
    """
    if not isinstance(study, dict):
        raise CliError("study.json is not a JSON object")
    url = study.get("url")
    if not url:
        raise CliError("study.json records no instance URL")
    env = os.environ.get("SYSTEMSLAB_URL", "")
    if env and env != url:
        raise CliError(
            f"this study was created on {url} but SYSTEMSLAB_URL is {env}; "
            "unset it or set it to the study's instance")
    global URL_OVERRIDE
    URL_OVERRIDE = url
    print(f"{prog}: using the study's instance {url}", file=sys.stderr)


def run(args, check=True, input_text=None, stderr_sink=None):
    """Run `systemslab <args>` and return stdout as text.

    With `stderr_sink` (a list), a successful command's stderr lines are
    appended to it, so callers can pass on the CLI's warnings.
    """
    cmd = ["systemslab"] + list(args)
    if URL_OVERRIDE:
        cmd[1:1] = ["--systemslab-url", URL_OVERRIDE]
    try:
        proc = subprocess.run(
            cmd,
            input=input_text,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError:
        raise CliError("the `systemslab` CLI is not on PATH")
    if check and proc.returncode != 0:
        raise CliError(
            f"`{' '.join(cmd)}` exited {proc.returncode}: {proc.stderr.strip()}"
        )
    if stderr_sink is not None:
        stderr_sink.extend(l for l in proc.stderr.splitlines() if l.strip())
    return proc.stdout


def api(path):
    """GET a REST path through `systemslab api` and parse the JSON."""
    out = run(["api", path])
    try:
        return json.loads(out)
    except ValueError:
        raise CliError(f"`systemslab api {path}` did not return JSON: {out[:200]!r}")


def experiment(exp_id):
    return api(f"/api/v1/experiment/{exp_id}")


def context(ctx_id):
    return api(f"/api/v1/context/{ctx_id}")


def context_experiment_ids(ctx_id):
    return [e["experiment_id"] for e in context(ctx_id).get("experiments", [])]


def queue_ids():
    """Queued experiment ids, highest priority first, as the CLI lists them."""
    out = run(["queue", "--limit", "1000", "-f", "id", "-A", "-H"], check=False)
    return [line.strip() for line in out.splitlines() if line.strip()]


def read_tsv(path):
    """Read a TSV with a header row into a list of dicts."""
    rows = []
    with open(path) as fh:
        header = None
        for line in fh:
            line = line.rstrip("\n")
            if not line:
                continue
            fields = line.split("\t")
            if header is None:
                header = fields
                continue
            rows.append(dict(zip(header, fields)))
    return rows
