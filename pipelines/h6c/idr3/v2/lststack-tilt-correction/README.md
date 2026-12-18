# Removing the ee − nn tip-tilt from an LST stack

`lststack_tilt_correction.toml` measures the relative ee − nn tip-tilt of the H6C IDR3.2 131-night LST stack. It then
writes a corrected copy of the stack with the same file names, which post-LST-binning pipelines and sky-model
generation can use in place of the original.

**Why.** Absolute calibration (`complex_phase_abscal`) fits the ee and nn phase gradients separately at every time and
channel. LST-cal aligns each night to the cross-night mean without moving that mean, so the stack's ee sky sits at an
angle d(ν, LST) from its nn sky. The shift mixes pseudo-Stokes I and Q. We measure the gradient
directly from the stack, without a source catalog, gain files or beam model.

**What this measures.** In each 2 MHz window we normalize each baseline's cross-spectrum to unit amplitude,
undo a trial linear phase ramp, then maximize the sum over channels of the coherent amplitudes. A common
phase per channel drops out. Unit weights limit the influence of very bright baselines but give weak and
strong phase measurements equal leverage. A two-component gradient is appropriate when the same sky
dominates both parallel hands. Direction-dependent beam differences and real Q
can bias the estimate. The fit constrains relative alignment only. Applying it all to ee uses nn as the reference.

A common rotation at fixed frequency and LST commutes with averaging. A correction on a stack cannot
recover decoherence from night-dependent gradients or undo a prior filter or source subtraction.

## Running in IDR3_2 on herapost-master

Use the shared analysis account with the HERA environment and Makeflow available. The following
examples assume that both source checkouts have the tilt files. A staged snapshot with the same
`src` layout also works. In that case use the snapshot's preparation script from the same working directory.
The setup copies the scripts and notebook into the run directory and uses the project's hera_opm tools.
It only builds the workflow. Run the last command in a persistent terminal.

```bash
cd /lustre/aoc/projects/hera/h6c-analysis/IDR3_2
conda activate h6c_idr3_2
bash src/hera_pipelines/pipelines/h6c/idr3/v2/lststack-tilt-correction/prepare_idr3_2.sh
cd makeflow-lststack-tilt/run
./makeflow_nrao.sh lststack_tilt_correction.mf 12
```

Run `../status.sh` from the Makeflow directory to check progress. Corrected copies go to
`tilt-corrected-131-nights/single_bl_reinpaint_1000ns` under IDR3_2.
This is a separate tree from the original `lststack-outputs-131-nights/`. Preparation rejects
an existing output tree, including a symlink. The two stacks retain identical filenames.
The notebook and fit table are in `makeflow-lststack-tilt/run/fit`. To resume, repeat the
Makeflow command in the same directory. Preparation requires new directories.

After the correction finishes, optionally measure the residual directly on the corrected data.
The verification setup checks for a complete run before it builds the second Makeflow.

```bash
cd /lustre/aoc/projects/hera/h6c-analysis/IDR3_2
bash makeflow-lststack-tilt/prepare_idr3_2.sh verify
cd makeflow-lststack-tilt/residual
./makeflow_nrao.sh lststack_tilt_correction.mf 12 && ../report.sh
```

## Running on other input paths

From this directory with hera_opm and the HERA analysis environment available, select a single stack.
Use the directory containing the notebook from hera_notebook_templates. Supply one or more directories
or explicit final sum paths. All paths must be accessible on workers.

```bash
python prepare.py --work-dir "$PWD/tilt_run" --output-dir "$PWD/tilt_corrected" \
    --notebook-dir /path/to/hera_notebook_templates/notebooks /path/to/single_bl_reinpaint_1000ns
cd tilt_run
makeflow_nrao.sh lststack_tilt_correction.mf 12
```

The launcher creates two new directories and writes a run-specific TOML and input manifest. It rejects
duplicate pairs. Directory discovery excludes preliminary and filtered files. Matching FR0filt siblings
are copied with the correction. Allow room for a second copy of the stack. Use `--conda-env` to override
the worker environment. Rerun Makeflow in the same directory to resume an interrupted run with unchanged
inputs and settings. Use fresh directories for a new selection or fit. OPM can warn about missing JDs
because the inputs have baseline names. This workflow does not group tasks by JD.

| Action | Runs | Does |
|---|---|---|
| `TILT_XSPEC` | per file | `tilt_xspec.py`: sums X = Σ_t w V_ee V_nn* per 0.25 h LST bin and per 4 channels, for baselines ≥ 30 m |
| `TILT_FIT` | once | `lststack_tilt_correction.ipynb`: fits d from the phase ramp that X carries across baselines, in 2 MHz windows per LST bin; smooths it in LST and frequency (DPSS: 1.5 h, 150 ns); writes the table `[TILT_OPTS] outdir/table_name` and the notebook beside it |
| `APPLY_TILT_CORRECTION` | per file | `apply_tilt_correction.py`: multiplies ee by exp(−iκ b·d), κ = 2πν/c, b = the file's uvw (east, north), with d interpolated to the file's LSTs and frequencies; writes the file, and its `.FR0filt` file, to `[TILT_OPTS] corrected_dir` |

The fit products are in `tilt_run/fit/`, including cross-spectrum sums in `xspec/`,
`lststack_ee_nn_tilt.npz` and `lststack_tilt_correction.html`. Every corrected file's history names
the table and its SHA256. Only the UVH5 files go in `tilt_corrected/`.

The corrected directory holds only the stacked files. Post-LST-binning products (flag waterfalls, re-inpainted files,
`lst_stacked_pulsar_model/`) are made again by running that pipeline with these files as its inputs.

## What changes

- **ee only** (`ee_share = 1`). Flags, nsamples and metadata are unchanged; autocorrelations (b = 0) are unchanged
  apart from their history.
- **en and ne are not corrected.** On redundantly averaged data, the correction of a cross-polarization depends on
  each antenna's position, not only on the baseline.
- **`.FR0filt` files.** The per-night FR=0 filter (±0.01 mHz) ran on nights that still carried the ramp, which changes
  through each night. Whatever the filter removed or left within that fringe-rate range is as it was in the
  uncorrected FR0filt stack, rotated by the ramp. Correcting each night before the filter would change that;
  correcting the stack cannot. This follows from the algebra and has not been measured.
- **Pulsars.** The rotation acts on the already-subtracted visibility, including the subtracted model.
  It preserves the magnitude of an ee residual. Refit any stacked pulsar model on the new files.

## Checks

- Figure 5 tests the sign and scale on a sample of fitted bins. The notebook requires the RMS in each
  component to fall by half when its original RMS is at least 0.5 arcmin. This uses the same sums as the fit.
- To measure the residual on the actual output files, return to the pipeline directory and run
  `python prepare.py --measure-only --work-dir tilt_check --notebook-dir /path/to/hera_notebook_templates/notebooks tilt_corrected`.
  Run Makeflow in `tilt_check` as above. Compare the **before** points in its Figure 5 to those in the first run,
  or compare the unsmoothed `d_win` values (arcmin) on matching LST and frequency bins.
  This rereads the unfiltered files and does not apply a second correction.
- The writer rejects a table measured on corrected inputs, a previously corrected file, and in-place writes.
- In a split of IDR3.2 baselines at LST 7.50–7.75 h, fitting each half and removing its ramp on the other
  reduced the mean fitted magnitude from 5.77 to 0.05 arcmin near 157 MHz and from 1.53 to 0.31 arcmin
  near 173 MHz. Reversing the sign increased both. These are single-bin, unsmoothed checks.
  A separate test with a known (+6, −4) arcmin injection on 144 simulated cross-spectra recovered both
  components to within 0.022 arcmin across LST 6–8 h on the smoothed table.
