# Arms as rounds inside one job

Use this only when the decision table in `SKILL.md` picks it: a host reserved
for the study, a deep queue, short arms, and a boot or build too expensive to
repeat per arm. Otherwise submit one experiment per arm.

## Shape

```sh
set +e
mkdir -p out
echo 1 > out/status
ARMS="baseline baseline-again candidate"
ROUNDS={ROUNDS}
printf 'round\tarm\tstart\tend\tstatus\ttput\n' > out/rows.tsv
for r in $(seq 1 "$ROUNDS"); do
  # Rotate the order each round so no arm always runs first or last.
  set -- $ARMS
  order=""
  for i in $(seq 0 $(( $# - 1 ))); do
    j=$(( (i + r - 1) % $# + 1 ))
    order="$order ${!j}"
  done
  for arm in $order; do
    reset_state "$arm"                      # drop caches, restart the server, clear data
    start=$(date -u +%FT%TZ)
    timeout --kill-after=30 {ARM_TIMEOUT} run_arm "$arm" > "out/r$r-$arm.txt"
    rc=$?
    tput=$(awk '/throughput/ {print $2}' "out/r$r-$arm.txt")
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$r" "$arm" "$start" "$(date -u +%FT%TZ)" "$rc" "$tput" >> out/rows.tsv
    [ "$rc" = 0 ] && echo "RESULT round=$r arm=$arm tput=$tput"
    echo "-- round $r arm $arm status $rc $(date -u +%FT%TZ)"
  done
done
echo 0 > out/status
tar czf rounds.tgz out
exit 0
```

`sl-collect` reads the `RESULT` lines. Group them by arm rather than by
experiment: `sl-collect <id> --metric tput --group-by arm --baseline baseline
--control baseline-again`.

## Rules

- Rotate or shuffle the arm order per round. A fixed order puts warm-up,
  thermal and cache effects on the same arm every time.
- Include the baseline-again arm. The floor inside one job is usually
  narrower than across hosts, and it has to be measured, not assumed.
- Reset the state each arm depends on before it runs: page cache
  (`echo 3 > /proc/sys/vm/drop_caches`), the server process, data files,
  CPU frequency settings. An arm that inherits the previous arm's state
  measures the transition.
- Print the `RESULT` line and append the row as each arm finishes. A job that
  times out or is cancelled keeps every printed line in its log; rows saved
  only at the end are lost with it.
- Set the job's timeouts from a measured round: run one round, time it, and
  allow rounds x that plus margin. Give each arm its own `timeout` so one hung
  arm does not take the job's whole budget.
- Upload the rows even when a round fails, with the status-file shape from the
  `systemslab` skill's `references/specs.md`.
- Each round's timestamps let you cut the job's metrics recording into arms
  (the `systemslab-metrics` skill).
