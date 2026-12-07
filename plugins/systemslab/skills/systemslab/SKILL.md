---
name: systemslab
description: Run work on a SystemsLab instance and read what it produced. Name the instance before submitting, write TOML specs that the interpolator renders as intended and that run under the `set -xe` shell, check a spec before submitting it, stage inputs on a described context, wait within a time budget without a bare `sleep`, and take the verdict from the experiment state plus the run's own result lines. Use when writing, validating, submitting, waiting on or debugging a SystemsLab experiment; when a job stays `pending`, a wait never returns, or an artifact seems missing; when more than one SystemsLab instance is configured; when reading a context's description, logs or artifacts; and before treating an exit status or a green experiment as the result.
---

# SystemsLab

Each job has its host to itself while it runs. An experiment is one or more
jobs, and a context groups experiments into a study. A TOML spec is parsed as
TOML, then its parameters are substituted, then each shell step runs in bash.
Hosts, tags and extra actions belong to the instance, so look them up before
planning.

The scripts named below are in the `scripts/` directory next to this
SKILL.md. Run them by absolute path (`<directory of this SKILL.md>/scripts/
sl-wait`); the examples abbreviate it to `scripts/`. They need Python 3.9 or
later and the `systemslab` CLI on `PATH`, and they print which instance they
are talking to before doing anything.

## 1. Name the instance

A user can have several instances, for example a self-hosted one and a
cloud-backed one. The CLI and the MCP server each choose theirs when they
start, and nothing makes them agree.

- The CLI uses `--systemslab-url`, else `$SYSTEMSLAB_URL`, else a
  `.config/systemslab.toml` in the working directory or a parent, the user
  config file, `/etc/systemslab/systemslab.toml`, or a local server. `--help`
  shows only the environment value, so set `SYSTEMSLAB_URL` (or pass the
  flag) when it matters which instance a command reaches.
- The MCP server is fixed for the session and names its instance in its
  server instructions.
- An id that comes back "not found" or `400 Bad Request` usually belongs to
  another instance. It does not mean the object was deleted.

If the user has not said which instance the work belongs on and more than one
is configured, ask. A host list, a threshold or a measurement from one
instance says nothing about another. A script that submits work should take
the URL from a variable specific to the project, or refuse to run, rather than
inherit `SYSTEMSLAB_URL` from the shell. `sl-study` records the URL when it
creates a study and refuses to submit to any other.

## 2. Find out what exists

- **Hosts:** `systemslab host list` shows `state` and `tags`.
  A job runs only on a host carrying all of its tags.
  On a cloud-backed instance the list can be empty, because hosts are
  launched on demand from virtual tags: `systemslab infra tag list`, or the
  MCP `infra_catalog` (`references/cloud.md`).
  Never plan from a host list remembered from an earlier session.
- **The instance's own guides:** `read_guide` (MCP) with a topic:
  `experiment-specs`, `connecting-jobs`, `coordinating-jobs`,
  `job-environment`, `metrics`, `contexts-and-workspaces`, `notebooks`.
- **Prior work:** before writing a spec, look for one that already does the
  job, in the repository and on the instance.
  `systemslab context list --name <regex>` finds earlier studies.
  `systemslab api /api/v1/context/<id>` returns a context's description and
  experiments as JSON; `context show` does not print the description.
  `systemslab api /api/v1/experiment/<id>/spec` returns the spec an
  experiment ran with.

## 3. Write the spec

Read `references/specs.md` before writing one. Start from a template in
`templates/`:

| Template | For |
| --- | --- |
| `verdict.toml` | One job that runs work, keeps its output whether or not the work passed, and reports a verdict |
| `client-server.toml` | A server job and a client job that meet at barriers |
| `build.toml`, `run-from-build.toml` | Build once from staged source, copy the binary to the context, run many arms from it |

Each template follows the same rules:
- Every step has a `label`.
- The work ends `exit 0` after writing its real status to a file. The uploads
  come next, and a last step re-raises the recorded status.
- The work prints one `RESULT key=value ...` line per measurement on stdout,
  which `sl-collect` reads.
- Long work prints progress to stdout as it goes. Output written only to a
  file is invisible in the job log until the job ends.

## 4. Check the spec before submitting it

```sh
scripts/sl-preflight spec.toml -p KEY=VALUE ...
```

It renders the spec with `systemslab evaluate`, then reports:
- shell steps that `bash -n` rejects;
- barrier names that only one job uses;
- two jobs that can only run on the same single host;
- `{{` or a leftover `{NAME}` in shell;
- upload steps whose `name` renames the artifact;
- deprecated action names.

`evaluate` refuses a TOML spec with a `[matrix]` until every matrix axis is
pinned with `-p`. Check one variant of each shape.

## 5. Put the study in a described context

Every study is one context, and every context gets a markdown description
written before the first submission: the question, what varies and what is
fixed, the baseline, and the prediction with the result that would refute it.
The `systemslab-study` skill has the template. Upload inputs to the context
before submitting anything:

```sh
scripts/sl-study new <dir> --name <study> --description-file desc.md \
    --src <repo> --upload <file> ...
```

or by hand:

```sh
CTX=$(systemslab context new --name <study> --description-file desc.md \
      --output-format short)
systemslab artifact upload input.tgz --context "$CTX"
systemslab submit spec.toml --context "$CTX" -p KEY=VALUE
```

A spec fetches an input with a `systemslab/download-artifact` step
(`references/specs.md`, "Getting a local file into a run"). A TOML
`[matrix]` submit without `--context` creates a context and marks it complete
when the variants are submitted; a complete context accepts nothing more.
With `--context <id>` the context stays open, so arms can be added later with
`sl-study submit` or `systemslab submit --context`.

Never cancel, reprioritise or resubmit an experiment you did not submit, and
leave `--priority` at its default unless the user asks for another. Check how
long a running job has been going before cancelling one of your own, since
its partial results go with it.

## 6. Wait within a budget

`systemslab experiment monitor <id>` blocks until the experiment ends,
prints its final state, and exits 0 only on `success`. With `--timeout` it
can return before the end, without a final line; check the state after.
`systemslab context monitor <ctx>` does the same for a whole context (it
also exits 0 for a context that ended `empty`).
`sl-wait` watches several experiments at once and prints each queued one's
position in the queue:

```sh
scripts/sl-wait <id>... [--context CTX] [--budget 540]
```

It exits 0 if every experiment succeeded, 1 if one did not, and 3 if the
budget ran out while they were still running.

- Size each wait to what the caller can afford. Some agent tools stop a
  command after about 10 minutes, so run longer waits in the background, or
  call the command again.
- Do not put `sleep N` in front of a status command. Claude Code refuses a
  foreground `sleep`, and a fixed sleep cannot return early when the state
  changes.
- Under a hard time limit (a delegated task, a CI step), submit, record the
  experiment and context ids where the next session will find them, and stop.
  Scoring finished runs later is cheaper than losing them to a timeout.
- `submit --wait` is an alias of `submit --tail`. It follows the logs, and
  its exit status says nothing about whether the experiment succeeded.
- The MCP `wait_for_experiment` returns after `timeoutSeconds` (default 300,
  at most 1800) with `timedOut: true`, and some clients move a long tool call
  to the background. Call it again; it does not mean the experiment ended.
- An experiment in `pending` can already have running jobs. Read the job
  states (`experiment show`, or `sl-wait`) before telling anyone it is
  queued.

## 7. Read what it produced

Take the verdict from two things: the experiment state, and a result line or
file that the run itself wrote. A green experiment whose work step ended
`exit 0` without a re-raise, or that skipped its measurement, is not a
result.

```sh
scripts/sl-collect --study <dir> --metric <key> --baseline <label> --control <label>
systemslab logs --experiment <id> --source stdout --tail 50
systemslab logs --experiment <id> --job <name> --grep error
systemslab artifact list --experiment <id>
systemslab artifact download --artifact <artifact-id> -o file
systemslab artifact download-all <id> -o out/ --uuid-folder-names
```

- `--source stdout` leaves out the `set -x` trace, which goes to stderr. A
  `--grep` without it also matches the traced commands that echo the same
  text.
- `experiment show` gives no exit code or failing step for a failed job;
  read the end of its log.
- The server runs an experiment again when a job is lost or errors, so one
  experiment can have several runs. `experiment show`, `logs` and
  `artifact list` take `--run N` to read an earlier one.
- When the study is done, write the findings into the context description
  (`systemslab context describe <ctx> --file desc.md`). Run
  `systemslab context complete <ctx>` when no more experiments will join it.

`references/cli.md` lists the exact commands, flags and MCP parameter names,
and the commands agents most often guess that do not exist.

## What to read

| Task | Read |
| --- | --- |
| Write or fix a spec: interpolator, step keys, `set -xe`, exit status, staging a file, distro differences, destructive steps | `references/specs.md` |
| Exact CLI commands and flags, MCP tool parameters, output formats for scripts | `references/cli.md` |
| Placement, tags, `pending` that never starts, barriers between jobs | `references/jobs.md` |
| A cloud-backed instance: virtual tags, caps, approvals, cost, spot, instance quirks | `references/cloud.md` |
| Jsonnet specs: helpers, KPIs, postprocessing | `references/jsonnet.md` |
| Design and run a study of several arms, and report it | the `systemslab-study` skill |
| Read, query or window the recorded metrics; profile inside a job | the `systemslab-metrics` skill |

## Never

- Never submit before naming the instance the CLI or the MCP server points
  at.
- Never read `submit --wait`'s exit status, or a job's exit status, as the
  work's verdict.
- Never put a bare `sleep` in front of a status command, or block past the
  caller's time budget.
- Never upload an input after `submit`.
- Never write a rendezvous between jobs other than a `barrier`.
- Never cancel or reprioritise another person's experiment.
