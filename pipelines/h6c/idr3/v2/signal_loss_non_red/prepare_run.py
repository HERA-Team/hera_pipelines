#!/usr/bin/env python3
"""Inventory H6C IDR3 inputs and build a hera_opm Makeflow."""

import argparse
import json
from pathlib import Path
import re
import shlex
import shutil
import sys
import tarfile


HERA = Path("/lustre/aoc/projects/hera")
ANALYSIS = HERA / "h6c-analysis"
COLD = Path("/home/herastore02-4/analysis_cold_storage")
COLD_POST = Path("/home/herastore02-1/H6C_IDR3")
NOTEBOOK = "h6c_idr3_calibrate_nonredundant.ipynb"
WORKFLOW = "signal_loss_non_red"


def require_file(paths, label):
    for path in paths:
        if path.is_file():
            return path.absolute()
    searched = ", ".join(map(str, paths))
    raise ValueError(f"Missing {label}. Looked in {searched}")


def stage_archive(archive, needed):
    """Copy only requested regular files, discarding archive path prefixes."""
    remaining = dict(needed)
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            name = Path(member.name).name
            if name not in remaining or not member.isfile():
                continue
            with tar.extractfile(member) as source, remaining[name].open("xb") as dest:
                shutil.copyfileobj(source, dest, length=1024 * 1024)
            del remaining[name]
            if not remaining:
                return
    example = ", ".join(list(remaining)[:5])
    raise ValueError(f"{archive} is missing {len(remaining)} required members: {example}")


def get_nightly_flags(directories, jd):
    for directory in directories:
        round3 = directory / f"zen.{jd}.flag_waterfall_round_3.h5"
        round4 = sorted(directory.glob(f"zen.{jd}.*.flag_waterfall_round_4.h5"))
        round5 = sorted(directory.glob(f"zen.{jd}.*.flag_waterfall_round_5.h5"))
        incoherent = directory / f"zen.{jd}.incoherent.flag_waterfall_round_5.h5"
        if not (round3.is_file() and round4 and incoherent.is_file()):
            continue
        # The two notebooks can skip different sources if their in-range data are flagged.
        paths = [round3, *round4, *round5]
        if all(path.is_file() for path in paths):
            return [str(path.absolute()) for path in paths]
    raise ValueError(f"Missing a complete set of Round 3–5 waterfalls in {directories}")


def plan(args):
    jd = args.jd
    initial = args.initial_dir or ANALYSIS / "IDR3" / jd
    cold = COLD / f"{jd}_analysis"
    post = ANALYSIS / "IDR3_2" / jd
    raw = args.raw_dir or HERA / "H6C" / jd
    nightly_dirs = [args.cleanup_dir] if args.cleanup_dir else [
        post / "single_baseline_files", COLD_POST / f"{jd}_analysis" / "single_baseline_files"
    ]
    nightly = get_nightly_flags(nightly_dirs, jd)
    posterior = require_file(
        [directory / f"{jd}_aposteriori_flags.yaml" for directory in (initial, cold, post)],
        "the a posteriori flag YAML",
    )

    run = (args.run_dir or ANALYSIS / "IDR3_2" / "makeflows" / WORKFLOW / jd).resolve()
    output_dir = (args.output_dir or ANALYSIS / "IDR3_2" / f"{WORKFLOW}_outputs" / jd).resolve()
    notebook = require_file([args.notebook], "the notebook template")
    reference_stream = "diff" if args.stream == "diff" else "sum"
    raw_files = sorted(
        path for path in raw.glob(f"zen.{jd}.*.{reference_stream}.uvh5")
        if re.fullmatch(rf"zen\.{jd}\.\d{{5}}\.{reference_stream}\.uvh5", path.name)
    )
    if args.start_at is not None:
        raw_files = [path for path in raw_files if path.name.split(".")[2] >= args.start_at]
    if not raw_files:
        raise ValueError(f"No matching raw {reference_stream} UVH5 files in {raw}")
    if args.limit is not None:
        raw_files = raw_files[:args.limit]

    staging = {}
    rows = []
    sources = {
        "cal": (".sum.smooth.calfits", args.cal_dir, f"{jd}_smooth_calfits.tar.gz"),
        "round1": (".sum.flag_waterfall.h5", args.round1_dir, f"{jd}_flag_waterfalls.tar.gz"),
    }
    for raw_file in raw_files:
        prefix = raw_file.name.removesuffix(f".{reference_stream}.uvh5")
        match = {}
        for kind, (suffix, override, archive_name) in sources.items():
            name = prefix + suffix
            loose = [override / name] if override else [initial / name, cold / name]
            try:
                match[kind] = str(require_file(loose, kind))
            except ValueError:
                if override:
                    raise
                archive = require_file([cold / archive_name, initial / archive_name], kind)
                target = run / "inputs" / name
                staging.setdefault(archive, {})[name] = target
                match[kind] = str(target)

        for stream in ("sum", "diff") if args.stream == "both" else (args.stream,):
            data = require_file([raw / f"{prefix}.{stream}.uvh5"], "raw visibility file")
            rows.append({
                "data": str(data),
                **match,
                "antenna": str(require_file(
                    [initial / f"{prefix}.sum.antenna_flags.h5", cold / f"{prefix}.sum.antenna_flags.h5"],
                    "antenna flags",
                )),
                "round2": str(require_file(
                    [initial / f"{prefix}.sum.flag_waterfall_round_2.h5",
                     cold / f"{prefix}.sum.flag_waterfall_round_2.h5",
                     post / f"{prefix}.sum.flag_waterfall_round_2.h5"],
                    "Round 2 flags",
                )),
                "output": str(output_dir / f"{prefix}.{stream}.smooth_calibrated.flagged.ee_nn.lt60m.uvh5"),
            })
    # OPM names each job after an input file. Use the first raw file in each batch.
    tasks = {
        Path(rows[i]["data"]).name: rows[i:i + args.files_per_task]
        for i in range(0, len(rows), args.files_per_task)
    }
    manifest = {
        "output_dir": str(output_dir),
        "posterior": str(posterior),
        "nightly_flags": nightly,
        "tasks": tasks,
    }
    return run, notebook, manifest, staging


def prepare(run, notebook, manifest, staging):
    import toml
    from hera_opm.mf_tools import build_makeflow_from_config

    anchors = [task[0]["data"] for task in manifest["tasks"].values()]
    for path in (str(run), *anchors):
        if shlex.quote(path) != path:
            raise ValueError(f"hera_opm requires shell-safe paths for the work directory and raw files: {path}")

    # A fresh run directory keeps earlier manifests and results available for retries.
    run.mkdir(parents=True, exist_ok=False)
    for name in ("inputs", "tmp", "notebooks"):
        (run / name).mkdir()
    for archive, files in staging.items():
        print(f"Staging {len(files)} files from {archive}", flush=True)
        stage_archive(archive, files)

    source = Path(__file__).resolve().parent
    shutil.copyfile(notebook, run / NOTEBOOK)
    shutil.copytree(source / "task_scripts", run / "task_scripts")
    kernel = run / "jupyter" / "kernels" / "idr3-signal-loss"
    kernel.mkdir(parents=True)
    (kernel / "kernel.json").write_text(json.dumps({
        "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
        "display_name": "H6C IDR3", "language": "python",
    }) + "\n")
    (run / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    config_path = run / f"{WORKFLOW}.toml"
    config = toml.load(source / config_path.name)
    config["Options"]["path_to_do_scripts"] = str(run / "task_scripts")
    config["Run"]["directory"] = str(run)
    config_path.write_text(toml.dumps(config))
    build_makeflow_from_config(anchors, str(config_path), work_dir=str(run))


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jd", help="integer observing night, e.g. 2459935")
    parser.add_argument("--notebook", type=Path, required=True, help=f"path to {NOTEBOOK}")
    parser.add_argument("--raw-dir", type=Path, help="directory of raw UVH5 files for this JD")
    parser.add_argument("--initial-dir", type=Path, help="IDR3 part 1 directory for this JD")
    parser.add_argument("--cleanup-dir", type=Path, help="IDR3.2 single_baseline_files directory")
    parser.add_argument("--cal-dir", type=Path, help="directory of already unpacked smooth calfits")
    parser.add_argument("--round1-dir", type=Path, help="directory of already unpacked Round 1 flags")
    parser.add_argument("--run-dir", type=Path, help="new Makeflow working directory for this JD")
    parser.add_argument("--output-dir", type=Path, help="UVH5 output directory for this JD")
    parser.add_argument("--stream", choices=("sum", "diff", "both"), default="sum")
    parser.add_argument("--start-at", help="start at or after this five-digit fractional JD")
    parser.add_argument("--limit", type=positive, help="limit to N matching raw timestamps")
    parser.add_argument("--files-per-task", type=positive, default=4)
    parser.add_argument("--max-active", type=positive, default=16, help="maximum concurrent array tasks")
    parser.add_argument("--prepare", action="store_true", help="stage inputs and build the Makeflow")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{7}", args.jd):
        parser.error("provide a 7-digit integer JD")
    if args.start_at is not None and not re.fullmatch(r"\d{5}", args.start_at):
        parser.error("--start-at needs a five-digit fractional JD, e.g. 25792")

    try:
        run, notebook, manifest, staging = plan(args)
        ntasks = len(manifest["tasks"])
        nfiles = sum(map(len, manifest["tasks"].values()))
        print(f"{nfiles} raw files across {ntasks} Makeflow jobs for JD {args.jd}")
        print(f"{len(manifest['nightly_flags'])} nightly waterfalls")
        print(f"Run directory: {run}")
        print(f"UVH5 output directory: {manifest['output_dir']}")
        for archive, files in staging.items():
            print(f"Archive input: {len(files)} files from {archive}")
        if args.prepare:
            prepare(run, notebook, manifest, staging)
            print(f"cd {shlex.quote(str(run))}")
            print(f"makeflow_nrao.sh {WORKFLOW}.mf {args.max_active}")
    except (ImportError, OSError, ValueError, tarfile.TarError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
