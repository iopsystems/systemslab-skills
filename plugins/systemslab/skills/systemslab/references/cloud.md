# Cloud-backed instances

On an instance with an infrastructure manager, hosts are launched on demand.
A job's tag names a virtual tag; the manager launches an EC2 instance for it,
runs the tag's setup script, starts the agent, and terminates the instance
when the job is done. `systemslab host list` can be empty while work is
running fine.

## Find what can be launched

```sh
systemslab infra tag list                 # virtual tags and their launch fields
systemslab infra tag show <tag>           # AMI, setup script, instance types
systemslab infra status                   # fleet summary: running, pending, caps
systemslab infra requests --state <s>     # instance requests and their states
systemslab infra log --context-id <ctx>   # launches, assignments, terminations
```

The MCP equivalents are `infra_catalog`, `infra_status`, `infra_requests` and
`infra_machine_log`.

- One job takes one fresh instance. Nothing persists between jobs on a
  virtual tag, so every job builds or downloads what it needs.
- The setup script runs as root before the agent starts. Changing it with
  `infra tag edit` replaces any warm instances. Check a change with
  `infra tag validate` (or `infra tag create ... --dry-run`) and run one smoke
  experiment on a new or edited tag before submitting a study to it.

## Cost before launch

State the cost before submitting anything that launches instances, and get
the user's agreement when it is more than they have already approved.

```sh
systemslab infra estimate --help
systemslab infra pricing --instance-type <type>
systemslab submit spec.toml --budget 20 --host-count 2 --instance-type <type>
```

- `--budget` refuses the submission when the on-demand estimate exceeds the
  figure, or when there is no run history to estimate from. It requires
  `--host-count`, and does not apply to a TOML matrix of more than one
  variant.
- Budget against the on-demand figure. Spot prices are lower but an instance
  can be reclaimed, and a reclaimed job ends `error`.

## Caps and approvals

- Launches are limited per tag, across the deployment, and per context
  (`context new --max-instances`). An experiment waits in the queue when a
  cap is reached, which looks the same as waiting for a free host.
- A deployment can require approval for each launch. A request then waits in
  `awaiting_approval` until someone runs `infra approve <request>` or
  `infra deny`. Approving is the user's decision, not the agent's.
- `infra requests` shows why nothing is launching: a request parked for
  approval, a capacity error from EC2, or a cap.

## Time limits and retries

- The agent ends a job that runs longer than its `experiment_timeout`, 12 h by
  default. A deployment can set another value; ask before relying on a
  longer one.
- An experiment whose run ends with a lost or errored job (a lost instance, a
  spot reclaim) is run again by the server, up to the server's
  `max_experiment_runs` (8 by default). Each run launches and bills new
  instances. A spec that loses its host every time can cost several times
  the estimate before it stops; watch the run number in `experiment show`.
- Each run keeps its own logs and artifacts. Read an earlier one with
  `experiment show <id> --run N`, `logs --experiment <id> --run N` and
  `artifact list --experiment <id> --run N`.
- Long holds on spot capacity are more likely to be interrupted. For a run of
  hours, use on-demand or split the work into shorter experiments.

## Differences from a static host

- Do not assume `HOME` is set in a job. Set it, or use absolute paths, before
  running tools that write under it (`cargo`, `pip`, `git config`).
- Instance-store NVMe devices are not always enumerated in the same order.
  Select the device by model (`lsblk -dno NAME,MODEL`), never by name.
- The image's libc and toolchain can be older than a prebuilt binary expects.
  Build on the instance, or check the binary runs as the first step.
- Network performance depends on the instance type and on placement. Put the
  instance type in the context description and in each result row, and
  compare arms only on the same type.
