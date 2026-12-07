# CLI and MCP reference for agents

The commands below are the ones agents need most, with the argument forms that
work. Run `systemslab <command> --help` when in doubt; the help is current for
the installed version.

## Ids and arguments

- Ids are full UUIDs. A prefix is rejected ("invalid length" or "invalid
  group count").
- Some commands take the id as a positional argument and others need a flag:

| Positional | Flag |
| --- | --- |
| `experiment show <id>` | `logs --experiment <id>` |
| `experiment monitor <id>` | `artifact list --experiment <id>` |
| `experiment cancel <id>` | `artifact download --artifact <id> -o <file>` |
| `context show <id>` | `promql --experiment <id> '<query>'` |
| `context monitor <id>` | `experiment list --context <id>` |
| `context describe <id> --file f.md` | |
| `artifact download-all <id>...` | `artifact download-all --context <id>` |

- `host show`, `host drain` and `host reactivate` take a host UUID, not a
  name. Look it up at the time of the call
  (`systemslab host list --name '^<name>$' -f id -H -A`); a host's UUID changes
  when its agent registers again.
- `logs --job` takes a job name when `--experiment` is also given. `promql
  --job` takes a job UUID.

## Commands that do not exist

Agents guess these often: `experiment status`, `experiment info`,
`experiment get`, `experiment logs`, `experiment spec`, `context create`,
`action list`, `systemslab list`, `systemslab --url`. Use `experiment show`,
`logs`, `api /api/v1/experiment/<id>/spec`, `context new` and
`--systemslab-url`. `artifact list` has no `--context`; use
`systemslab api "/api/v1/artifact?context=<id>"`.

## Output for scripts

- `--output-format short` makes `submit`, `context new` and `artifact upload`
  print only the new id, and `workspace create` print only the slug. The `show` commands print the same
  text in both formats and have no JSON output.
- For JSON, use the REST API through the CLI, which handles authentication:

```sh
systemslab api /api/v1/experiment/<id>        # state, jobs with state/start/end/tags, artifacts, params, priority
systemslab api /api/v1/context/<id>           # name, description, state, experiments
systemslab api /api/v1/experiment/<id>/spec   # the spec as submitted
systemslab api "/api/v1/artifact?context=<id>"
```

- List commands take `-f <field>` (repeat it for several fields), `-H` (no
  header), `-A` (unaligned) and `-F <sep>`:

```sh
systemslab experiment list --context <ctx> -f id -f name -f state -H -A -F $'\t'
systemslab queue -f id -f priority -f name -H -A
```

- `experiment list` and `context list` return 100 rows by default; pass
  `--limit` or page with `--before <last id>`. `experiment list --state` takes
  `pending` (nothing running yet) and `running` as well as the terminal
  states.
- `systemslab graphql` runs a query; `contextById(id:)` and `experimentById`
  read single objects. Introspecting the whole schema prints about 100 KB,
  which overflows most tool results; query `__type(name: "...")` for one type
  instead.

## States

| Level | Not finished | Finished |
| --- | --- | --- |
| experiment | `pending` (the CLI splits it into `pending` and `running`) | `success`, `failure`, `error`, `cancelled`, `timeout` |
| job run | `unscheduled`, `scheduled`, `running` | `complete`, `failed`, `cancelled`, `lost`, `error`, `timeout` |
| context | `open`, `pending` | `complete` (with a status: `success`, `failure`, `error`, `cancelled`, `empty`), `cancelled` |

A wait loop that matches job states (`complete`, `failed`) against the
experiment's state never ends. A loop that treats empty output (a network
error, a wrong instance) as finished ends early. `experiment monitor`,
`context monitor` and `sl-wait` handle both.

`experiment cancel` cancels a running experiment as well as a queued one. Cancelling one that has just been cancelled exits 1
with "already cancelled or completed"; check the state rather than the exit
code.

## MCP tools

The `systemslab mcp` server covers the same ground. Parameter names are
camelCase except on `get_logs`:

| Tool | Parameters (required first) |
| --- | --- |
| `get_experiment`, `cancel_experiment` | `experimentId` |
| `wait_for_experiment` | `experimentId`, `timeoutSeconds` (default 300, at most 1800) |
| `get_logs` | `experiment_id`, `job`, `step`, `source` (`stdout`/`stderr`/`agent`), `grep`, `tail`, `offset`, `limit` |
| `get_experiment_spec` | `experimentId` or `contextId` |
| `submit_experiment`, `validate_spec` | `spec` is the spec text, not a file path |
| `download_artifact` | `artifactId`, `outputPath` (its directory must exist) |
| `get_context_experiments` | `contextId`, `fullDescription` |
| `create_context` | `name`, `description`, `inherit`, `maxInstances`, `pinHosts`, `autoscale`, `workspace`, `labels` |
| `update_context` | `contextId`, `name`, `description` |
| `list_queue` | `contextId`, `name`, `limit` |
| `list_hosts` | `tag` |
| `query_metrics` | `query`, `experiment`, `job`, `run`, `artifact`, `start`, `end`, `step` |
| `list_metrics` | `experiment`, `job`, `run`, `artifact`, `start`, `end`, `limit` |
| `list_metrics_series` | `query`, `experiment`, `job`, `run`, `artifact`, `start`, `end`, `limit` |

A client that loads tool schemas lazily (Claude Code does) can send a call
before the schema is loaded, which fails with "missing field". Load the
schema and retry.

`validate_spec` and `submit_experiment` parse specs with the binary the MCP
server was started from. After a CLI upgrade, a session started earlier can
reject an action the CLI accepts; use the CLI then.

`list_actions` lists the built-in actions. An instance can provide more,
which nothing lists; ask the user, or read a working spec from that
instance.

`get_logs` caps its output at 200 events by default. Filter with `grep` and
`source = "stdout"`, or use `tail`, rather than raising `limit`: long lines
can overflow the result even within the event limit.

The MCP server signs in with the CLI's cached token. If its tools return
"not authenticated" while the CLI works, use the CLI for the rest of the
session.
