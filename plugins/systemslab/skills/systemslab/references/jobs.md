# Placement, queueing and barriers

How the scheduler places jobs, why an experiment stays `pending`, and how two
jobs in one experiment meet. The `connecting-jobs` and `coordinating-jobs`
guides (`read_guide`) cover addresses and barrier syntax; this file covers
what goes wrong.

## Placement

- A job runs on a host that carries all of its tags. Two tags that no single
  host carries together match nothing, and the job waits.
- The scheduler cannot express "not X". A host stays out of a pool only by
  lacking a tag. Before replacing a tag with one that looks equivalent, count
  the hosts each matches (`systemslab host list --tag <regex>`).
- Ask for the capability the work needs. A tag that names one host (a
  `host:<name>` style tag, where the instance has them) is for a deliberate
  same-host comparison: every arm of a study measured on the same machine.
- A fallback to a broader tag when the pinned host is busy changes the
  hardware under the measurement. Results from it are not comparable with the
  pinned runs.

## Why an experiment stays `pending`

Check these in order:

1. **Its jobs are running.** The experiment state stays `pending` until it
   finishes. Read the job states before reporting it as queued.
2. **It is behind other work.** `systemslab queue` lists queued experiments,
   highest priority first and oldest first within a priority. Priority orders
   the queue; it does not preempt a running job.
3. **No host matches.** Compare the job's tags with `host list`. A host in
   `draining`, `drained` or `locked` takes no new work, and one that has
   dropped out of the list (its agent stopped) leaves its jobs waiting with
   no error.
4. **Its jobs cannot be placed together.** The scheduler places every job of
   an experiment at once or none. Two jobs whose tags match only one host
   never start, even when the host is idle. An experiment of N jobs on N
   specific hosts waits until all N are free, so a fan-out across many hosts
   is better as N experiments of one job.

An experiment waits in the queue up to the server's `queue_timeout` (7 days
by default) before it ends in `timeout`. One that no registered host could
ever run, even with every host free (a tag no host has), ends in `timeout`
after `unschedulable_timeout` (6 hours by default). That includes two jobs
whose tags only one host matches: no assignment of hosts covers every job.
Neither case fails at submit.

## Exclusivity

One job runs per host. A running job has the machine to itself: there is no
co-tenant to drain. It does not stop a later job from finding the previous
job's files, page cache or leftover processes, and it does not stop a later
run from overwriting an earlier run's data on a shared device.

## Two jobs that must meet: a barrier

A rendezvous between jobs is a `systemslab/barrier` step. When a run ends,
its runner cancels every barrier it has not reached, and a peer blocked on
that barrier returns within seconds. A hand-written rendezvous (a socket
handshake, a marker file, a poll loop) holds the peer's host until its own
timeout when the other side dies.

- The long-lived side (a server) starts its work in a step with
  `background = true`, checks it is up, then reaches `server-ready` and
  finally a `done` barrier that keeps it alive.
- The short-lived side (a client) reaches `server-ready`, runs, uploads its
  results, and reaches `done` as its last step, so any earlier failure leaves
  the barrier unreached and releases the server.
- Check readiness with the service's own protocol or an HTTP health check in
  a bounded loop that also exits early if the server process died, and print
  the end of the server's log on timeout. A fixed `sleep` is not a readiness
  check.
- Clients address servers through `$<JOB>_ADDR` (for example
  `$SERVER_ADDR`). The job name is upper-cased with `-` and `.` replaced by
  `_` (`rpc-perf` gives `$RPC_PERF_ADDR`); replicas get
  `$<JOB><INDEX>_ADDR`. The variables are set when the job runs, not when the
  spec is evaluated. `<job>.systemslab.internal` resolves only on hosts with
  the `systemslab-nss` package; the variables always work. Servers listen on
  all interfaces.
- Barrier names must match exactly. A typo makes two barriers of one job
  each, both satisfied at once, and the jobs never meet. `sl-preflight`
  reports a barrier only one job uses.
- The agent's `experiment_timeout` (12 hours by default) bounds the whole
  job, barrier steps included; the job then ends in `timeout`. Without
  `timeout`, a barrier waits until it is released, a peer's run ends, or
  that limit is reached. An explicit `timeout` that elapses before the
  barrier is released fails the step, provided it is shorter than the time
  the job has left; it is capped at 7 days, and in TOML must be a literal
  number.
- A background step still running when the run ends is sent SIGTERM, then
  SIGKILL 10 s later. The job's state comes from its foreground steps, so
  this does not fail a run whose steps passed. When the server must flush or
  write output on shutdown, stop it in a final step and wait for it.
- A barrier step runs on the host's runner. Work inside something a step
  creates (a guest, a container) cannot reach one; signal readiness from the
  host side or have the client retry.
