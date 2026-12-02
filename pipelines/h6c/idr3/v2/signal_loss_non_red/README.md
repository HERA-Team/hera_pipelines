# H6C IDR3 single-night calibration and flagging

This workflow writes one calibrated UVH5 per raw file, keeping both integrations, all frequency channels, and the original sample counts for the selected records. It keeps `ee` and `nn` and each individual baseline in a redundant group with mean length strictly below 60 m, including autocorrelations. The notebook uses the IDR3 redundancy tolerance of 2 m. Output names end in `.smooth_calibrated.flagged.ee_nn.lt60m.uvh5`.

For JD 2459935, the 201 antennas in the scouting metadata give about 4,300 of 20,301 baselines after the length cut. Retaining two of four polarizations leaves about 10.6% of the original samples, an estimated 89% reduction in visibility payload. Compressed UVH5 sizes depend on the data and flags. [H6C scouting notebook](https://reionization.org/manual_uploads/HERA122_H6C_season_scout_v1.html#Table-1:-Per-Night-Scouting-Summary)

## Choose a night

Start with **JD 2459935**. It is in the 131-night IDR3 stack. Its a priori metadata gives an observed LST span of about 0.57–10.51 h, with a time cut ending at 0.98 h. This covers the requested LST interval 1–10 h at the scouting stage. JD 2459941 is a second candidate, spanning about 0.95–10.91 h with no a priori time cut. These are bounds from the observing and a priori metadata. The final usable integrations depend on the applied flags. [H6C scouting notebook](https://reionization.org/manual_uploads/HERA122_H6C_season_scout_v1.html#Table-1:-Per-Night-Scouting-Summary)

## Prepare and run at NRAO

Use the two source checkouts and the `h6c_idr3_2` environment on `herapost-master`. Set the paths below to your copies of the workflow and notebook. The workflow uses `hera_opm` to build the Makeflow, then runs through `makeflow_nrao.sh`.

```bash
conda activate h6c_idr3_2
idr3_2=/lustre/aoc/projects/hera/h6c-analysis/IDR3_2
pipeline="$idr3_2/src/hera_pipelines/pipelines/h6c/idr3/v2/signal_loss_non_red"
notebook="$idr3_2/src/hera_notebook_templates/notebooks/h6c_idr3_calibrate_nonredundant.ipynb"

python "$pipeline/prepare_run.py" 2459935 --notebook "$notebook"
```

The default mode checks file paths and reports the number of tasks and any archives needed. To prepare a single-file check, use a separate run directory.

```bash
python "$pipeline/prepare_run.py" 2459935 --notebook "$notebook" \
    --start-at 25792 --limit 1 \
    --run-dir "$idr3_2/makeflows/signal_loss_non_red/2459935-smoke" \
    --output-dir "$idr3_2/makeflows/signal_loss_non_red/2459935-smoke/uvh5" --prepare
```

`--prepare` builds the manifest, stages any required archive members, and generates `signal_loss_non_red.mf` and the wrappers from the pipeline TOML. It prints the launch commands. For the full night, add `--prepare` to the first command, then run:

```bash
cd "$idr3_2/makeflows/signal_loss_non_red/2459935"
makeflow_nrao.sh signal_loss_non_red.mf 16
```

The default run directory is `$idr3_2/makeflows/signal_loss_non_red/<JD>`. Use `--run-dir` to choose a new directory for a separate run. Makeflow logs, the manifest, staged inputs, and executed notebooks go in the run directory. Each job defaults to four raw files, one CPU, 16 GiB of RAM, and a one-hour task timeout. The last argument to `makeflow_nrao.sh` sets concurrency. Set `--max-active` to change that value in the printed command. [hera_opm launch instructions](https://github.com/HERA-Team/hera_opm#how-it-works)

The Slurm jobs write UVH5 files to `$idr3_2/signal_loss_non_red_outputs/<JD>/` by default. Use `--output-dir` to override the destination for the selected night. The jobs create that directory when they run.

The default stream is `sum`. Use `--stream both` for paired sum and diff files, or `--stream diff` for diff files alone. Both streams use the corresponding sum-derived gains and flags. To resume a failed run, rerun `makeflow_nrao.sh` in the same directory. Completed UVH5 files are skipped.

## Input products

| Input | Default location |
| --- | --- |
| Raw files | `/lustre/aoc/projects/hera/H6C/<JD>/` |
| Per-file `sum.smooth.calfits` and Round 1 waterfalls | Loose IDR3 files when available, otherwise `<JD>_smooth_calfits.tar.gz` and `<JD>_flag_waterfalls.tar.gz` in `/home/herastore02-4/analysis_cold_storage/<JD>_analysis/` |
| Per-file antenna flags, Round 2 waterfalls and nightly a posteriori YAML | `/lustre/aoc/projects/hera/h6c-analysis/IDR3/<JD>/` or its cold-storage directory, with IDR3.2 as an additional fallback for Round 2 and the YAML |
| Round 3 and all available Round 4 and 5 waterfalls, including Round 5 incoherent | `/lustre/aoc/projects/hera/h6c-analysis/IDR3_2/<JD>/single_baseline_files/` or `/home/herastore02-1/H6C_IDR3/<JD>_analysis/single_baseline_files/` |

Use `--raw-dir`, `--initial-dir`, `--cleanup-dir`, `--cal-dir`, or `--round1-dir` to point to another copy. Missing per-file products and mismatched flag grids raise errors. The workflow takes the union of the flags and matches waterfall samples by JD and frequency. Records with missing or flagged gains stay on the output grid and carry flags. Their values can remain in raw units, so downstream readers should honor the flag array. The calfits are the final smoothed solutions from part 1 and already include earlier calibration stages. [IDR3 data products](https://github.com/HERA-Team/H6C-IDR3#data)
