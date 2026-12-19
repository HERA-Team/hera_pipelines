# Night operations

Runs a pipeline over many nights, one makeflow (or more) per night: staging each night's raw data from the
librarian, building and running its makeflow, waiting for you to review it, then pruning it and archiving it to cold
storage. The manager can start each of those steps by itself, within limits on how many nights are in flight at once,
and stops at review.

Nothing here is specific to one pipeline. Each pipeline that uses it keeps an `operations/` folder of its own beside
its toml, with a `config.toml` that lists its steps, and the step scripts that are its own. The first is
[Phase II IDR1 v1's](../pipelines/phase_II/idr1/v1/operations/).

There are two layers:

- **Step scripts**: one bash script per step, each doing one step for one night. They hold all of the decisions
  about data (what to stage, what to delete, what goes to cold storage) and can be read, edited, and run by hand.
  Most are the pipeline's own; `scripts/run.sh` (run a makeflow in its toml's conda environment, or resume it) and `scripts/archive.sh` (copy to
  cold storage) are the same for every pipeline.
- **`manager.py` / `tui.py`**: works out where each night is from the files the steps leave behind, starts the
  next step for each night in its own detached `screen`, and shows it all. It never touches data itself, and keeps
  no state of its own beyond files, so quitting or restarting it never affects a running night.

## Running it

Steps must run on the host that `makeflow_nrao.sh` runs on (`herapost-master` at NRAO), so the manager runs there
too, with the pipeline's conda environment active (it needs `textual` for the TUI):

```bash
ssh herapost-master
screen -S p2_manager
conda activate phase_II_idr1
cd /lustre/aoc/projects/hera/phase-II-analysis/idr1/src/hera_pipelines
python operations/tui.py --config pipelines/phase_II/idr1/v1/operations/config.toml
```

Then detach with `Ctrl-A d`, and come back later with `screen -r p2_manager`. Inside screen the TUI is
keyboard-only: screen garbles mouse clicks, which would crash it.

The nights to process are in `nights.txt` beside the config, one JD per line (or add them with `n`). A night
that has started goes on by itself, step after step, up to review, and once you approve it, to the end. Auto mode
decides only whether new nights start too, in `nights.txt`'s order: it starts off, so until you turn it on with
`space`, a night starts only when you start it (`s`).

## What's recorded where

Every step runs through `scripts/step.sh`, which records how it went in `{state_root}/{JD}/`:

- `{step}.started`: when it started, on which host, as which process
- `{step}.exit`: its exit code and when it finished (missing while it runs)
- `logs/{step}.log`: everything it printed, added to on every rerun

`step.sh` refuses to run a step until every step before it has succeeded, or, for a step after review, until the
night has been approved; a refusal is recorded as the step failing, with the reason in its log. The manager adds
`{step}.launched` when it starts a screen, `{step}.requested` when you start one while there's no room for it (see
`s`), `{step}.max_jobs` when you give a makeflow's job cap, `approved` (who, when, and your note), `hold`, and
`notes` (each note you add, a line each, with when and who).
`ls` a night's folder there to see exactly what has happened. `{state_root}/auto_mode` holds auto mode's setting, and
`{state_root}/manager.lock` (the host and pid of the manager that launches things) stops a second manager from
launching anything as well: that one only watches, and takes over once the first has quit. A lock whose process has
gone, or is no longer a manager, doesn't count; one written on another host always does, so delete it by hand if
that manager is gone.

Each step runs in a screen named `{prefix}_{step}_{JD}`. When a step succeeds, its screen closes. When one fails,
its screen stays open at a shell in the relevant folder, so you can attach and look around.

A night's makeflow column reads like `7453/13044, 37 running, 63 queued`: jobs done out of all of them, then, of
the jobs makeflow has submitted, how many slurm is running and how many are still queued. Those two come from one
`squeue` each refresh, counting the jobs working in the night's makeflow folder. Without `squeue`, or if slurm lists
none of them, it shows makeflow's own count, `100 running`, which includes the queued ones.

The line at the top shows each limit beside what it limits: `in flight 12/12` (yellow once it's reached, red past
it), and the free space where the nights are and in cold storage, with `min_free_tb` and `cold_min_free_tb` (red
below them: below `cold_min_free_tb`, archive fails). Whenever a night that would otherwise start can't, for want of
room in flight or on disk, a line below says why (`NEW NIGHTS WAIT: ...`). A night waiting for room, whether in its
step's limit, in flight, or on disk, also says so, and why, in its details.

## Keys

| key | |
|---|---|
| `space` | auto mode on/off: whether new nights start by themselves (those under way carry on either way) |
| `s` | start the selected night's next step, or retry the one that failed (for a makeflow, or a step that goes right on to one, as build to run, it asks for that makeflow's job cap, which the night keeps). If there's no room for it, the night is "queued to stage" instead, and starts as soon as there is: before anything else, and whether auto mode is on or not. There's no room while the step's limit is full (say another night is staging), or, for a night that hasn't started, while `max_in_flight` nights are under way already or the disk is short of `min_free_tb`. `s` again takes it back. To take a night one step at a time, hold it (`h`) and press `s` for each step |
| `a` | attach to the night's screen, and `Ctrl-T d` to come back. The TUI gives it a command key of its own, `Ctrl-T`, so this works inside the manager's screen too (whose `Ctrl-A` it leaves alone); `Ctrl-T t` types a real `Ctrl-T`. From another terminal, `screen -d <its name>` also sends you back |
| `l` / `e` | read the current step's log / the failed makeflow jobs' logs (`:n` for the next one in `less`; not those of jobs makeflow retried until they succeeded, which have a `.out`) |
| `p` | hera_opm's `pipeline_status.py` report, for the night's makeflow. Once the night is pruned, which bundles the logs that report reads, it's the copy prune saved just before (`pipeline_status_report_{JD}.txt` in the makeflow folder, or in cold storage) |
| `y` / `h` | approve the night (its steps after review then run) / hold it, so nothing starts for it unless you start it (again to release) |
| `c` | add a note to the night, at any time. The NOTE column shows each night's newest note, whether added this way or given when it was approved or held, and the selected night's details list every note added with `c` |
| `n` | add nights to the queue |
| `o` | sort the nights by state (`state ▼`), or back to the queue's order. By state, they go through the steps in order (staging, staged, building, ..., review, approved, ..., done), with nights not yet started last, those queued to stage by hand first. In each state, held nights come after the rest, and the nights are in order of JD |
| `x` | Ctrl-C the running step. For a makeflow, that aborts its jobs |
| `R` | reset: forget a step and the ones after it, so they run again (by themselves, unless it's the first step or the night is held). Only markers are removed, never data |
| `q` | quit (everything running keeps running) |

## When things go wrong

- **A makeflow failed** ("run failed"): `e` shows the failed jobs' logs, `a` attaches to its screen. Fix what's
  wrong, exit that screen, and press `s` to resume the makeflow. Only the failed jobs, and those after them, rerun.
  The last attempt's error logs are kept in `previous_errors/attempt_N/` in the makeflow folder.
- **A step is "lost"**: it started but its screen is gone (a reboot, or a killed screen). Look at its log (`l`),
  then `s` to run it again.
- **A night isn't worth finishing**: hold it (`h`) so nothing more starts for it, and clean it up by hand.

## Running a night again from the start

Resetting a night (`R`) removes only its markers, never data, and build refuses to build over a makeflow that has
already run. So to run a night again from the start, at whatever point it has reached, first clear out what its last
run left, by hand:

1. If it has been archived, set its copy in cold storage aside, unless you're happy to lose it:
   `mv {cold_root}/{JD}_analysis {cold_root}/{JD}_analysis.replaced_$(date +%Y%m%d)`. Otherwise archive copies the
   new run over it file by file (it never deletes anything in cold storage): each file the new run makes again is
   overwritten, and each one only the old run made is left there, so the archive ends up a mix of the two runs.
   Delete the old copy by hand once you're happy with the new one.
2. Delete its folder and its makeflow folder, `{nights_root}/{JD}` and `{makeflow_root}/{JD}`. Once archived,
   they're in cold storage; before that, they hold only links to the staged raw data and what the makeflow made
   from it. If the night folder were left, the new run would write on top of the old one's products, and any it
   doesn't make again would stay, to be archived with the new run's.
3. `R` from stage, then `s`. If the night hasn't been pruned yet, its raw data are still staged, so reset from build
   instead. Either way its approval is withdrawn, so the new run waits for review again. Its notes stay, and each
   step's log is added to, so it still has the old run's too. The new run's notebooks replace the old one's in the
   notebook output repository.

## Without the TUI

The same things are available from the command line, in case you'd rather script them (`$OPS_CONFIG` can stand in
for `--config`):

```bash
python operations/manager.py --config CONFIG status
python operations/manager.py --config CONFIG tick --dry-run        # what the TUI would launch now
python operations/manager.py --config CONFIG launch run 2459861 --max-jobs 100   # or queues it (see s)
python operations/manager.py --config CONFIG approve 2459861 --note "looks fine"
python operations/manager.py --config CONFIG note 2459861 "RFI in the first hour"
python operations/manager.py --help                                # and the rest
```

A step can also be run in the foreground with `OPS_CONFIG=CONFIG bash operations/scripts/step.sh prune 2459861`.
A pipeline's own step scripts can even be run directly (`bash .../operations/prune.sh 2459861 <toml>`, which finds
the `config.toml` beside it), but then nothing is recorded, and nothing checks that the steps before it are done.

## Setting a pipeline up

Make an `operations/` folder beside the pipeline's toml, holding:

- **`config.toml`**, as in Phase II's:
  - `[paths]`: where each night's folders go (`nights_root`, `makeflow_root`, `raw_root`, `cold_root`,
    `state_root`), relative to the config. Nothing launches while any is still `FILL_ME_IN`.
  - `[workflow] steps`: the night's steps, in order, with `"review"` where each night should wait for you, and
    `toml`: the pipeline toml every step is given (a step can name its own).
  - `[steps.<step>]`, for steps that need any of: `script` (the default is `<step>.sh` beside the config, or else
    the shared one in `scripts/`), `toml`, `makeflow = true` (it runs its toml's makeflow, so the manager shows its
    progress and asks for a job cap), and `limit` (an entry in `[limits]` capping how many nights may be in this
    step, and any other step with the same limit, at once).
  - `[limits]`: `max_in_flight` (nights started but not yet done) and `min_free_tb` (free space on `nights_root`
    below which no new night starts), which even a night started by hand waits for; optionally `cold_min_free_tb`
    (archive fails, copying nothing, unless `cold_root` would still have this much free after the night's copy); and
    the limits the steps name.
  - `[makeflow]`: `max_jobs`, and optionally `time_limit`, slurm's time limit for each job that doesn't set its own
    with `--time` in its action's `extra_batch_options` (`run.sh` passes it to sbatch as `SBATCH_TIMELIMIT`;
    without it, a job gets its partition's default, which at NRAO is the `hera` partition's 100-day maximum).
  - `[manager]`: `name`, `poll_seconds`, `session_prefix`, `required_host`, `email`.
  - Any sections of the pipeline's own, which its scripts read with `cfg <section> <key>`.
- **`nights.txt`**: the queue.
- **the step scripts that are its own**, each run as `bash <script> <JD> [<toml>]`. Each starts with
  `source "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)/operations/scripts/common.sh" "$1"`, which reads
  the config and sets `NIGHT_DIR`, `MAKEFLOW_DIR`, `RAW_DIR`, `COLD_DIR`, and the rest, and defines helpers:
  `die`, `cfg`, `require_approved`, `delete_matching`, `delete_bundled`, `pack`, and `pack_makeflow_folder`.
  See `scripts/common.sh`.

A pipeline with two makeflows a night, as H6C has, lists two build and run pairs (`build`, `run`,
`build_post_inpaint`, `run_post_inpaint`), each with its own `toml`, and both runs with the same `limit`.

## Testing

`pytest operations/tests` runs the manager's own tests, on a toy pipeline (`tests/example_pipeline/`) and fake
stand-ins for the librarian, hera_opm's scripts, and mail (`tests/fake_bin/`). That includes nights going all the
way from staging to archived through the shared scripts. A pipeline's own tests (as in
`pipelines/phase_II/idr1/v1/operations/tests/`) use the same fakes, through `tests/support.py`.

`bash operations/tests/demo.sh` starts the TUI on four fake nights of the toy pipeline, so you can try it out with
real screens and no real data. `--pipeline pipelines/phase_II/idr1/v1/operations` runs Phase II's own steps instead.
