# Removing the ee − nn tip-tilt from an LST stack

`lststack_tilt_correction.toml` measures the relative ee − nn tip-tilt of the H6C IDR3.2 131-night LST stack. It then
writes a corrected copy of the stack with the same file names, which post-LST-binning pipelines and sky-model
generation can use in place of the original.

**Why.** Absolute calibration (`complex_phase_abscal`) fits the ee and nn phase gradients separately at every time and
channel. LST-cal aligns each night to the cross-night mean without moving that mean, so the stack's ee sky sits at an
angle d(ν, LST) from its nn sky. In the H6C stack d reaches ~12′ at 108–166 MHz and ~25′ below the FM band; it is
≲ 1.5′ above 166 MHz. The shift leaks pI into pQ. It is measured from the stack's own visibilities, so it needs no
gains, sky model or choice of nights.

**Why on the stack.** The stack's nights were rephased to each LST bin's centre before averaging, and d depends only
on (ν, LST). Correcting the average is therefore the same as averaging corrected nights, for everything but the FR=0
filter (below). The stack does not have to be rerun.

## Running

From a working directory for the makeflow, on the final stacked files, one per baseline:

```bash
build_makeflow_from_config.py -c lststack_tilt_correction.toml \
    /lustre/aoc/projects/hera/h6c-analysis/IDR3_2/lststack-outputs-131-nights/single_bl_reinpaint_1000ns/zen.LST.baseline.[0-9]*_*[0-9].sum.uvh5
```

The pattern leaves out the `.preliminary.sum.uvh5` files in the same directory; both scripts stop on any other name.
The `.FR0filt` files are corrected along with their `.sum.uvh5` files.

| Action | Runs | Does |
|---|---|---|
| `TILT_XSPEC` | per file | `tilt_xspec.py`: sums X = Σ_t w V_ee V_nn* per 0.25 h LST bin and per 4 channels, for baselines ≥ 30 m |
| `TILT_FIT` | once | `lststack_tilt_correction.ipynb`: fits d from the phase ramp that X carries across baselines, in 2 MHz windows per LST bin; smooths it in LST and frequency (DPSS: 1.5 h, 150 ns); writes the table `[TILT_OPTS] outdir/table_name` and the notebook beside it |
| `APPLY_TILT_CORRECTION` | per file | `apply_tilt_correction.py`: multiplies ee by exp(−iκ b·d), κ = 2πν/c, b = the file's uvw (east, north), with d interpolated to the file's LSTs and frequencies; writes the file, and its `.FR0filt` file, to `[TILT_OPTS] corrected_dir` |

Outputs, under `IDR3_2/lststack-outputs-131-nights/`:
- `tilt_correction/`: `xspec/`, the table `lststack_ee_nn_tilt.npz` and `lststack_tilt_correction.html`. The notebook
  is also linked from `IDR3_2/notebooks/lststack_tilt_correction/`.
- `single_bl_reinpaint_1000ns_tilt_corrected/`: the corrected stack. Every file's history starts with a line naming
  the table and its sha256.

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
- **Pulsars.** This stack was made after the per-night models of PSR J0630−2834 and J0742−2822 were subtracted from
  each night's ee and nn at one position. In the uncorrected stack, the pulsar's ee sits at the shifted position and
  the subtracted model's at the unshifted one. The correction moves both by d, so near each transit the ee residual
  keeps about the same size with the opposite sign. The LST-stacked pulsar model (post-LST binning) fits what
  remains in the corrected stack. This follows from the algebra and has not been measured.

## Checks

- The fit notebook refits the cross-spectrum sums after applying the table, and fails if the shift doesn't fall by
  half where it exceeds 0.5′.
- To measure what is left: copy the TOML, set `[TILT_OPTS] outdir` to a new directory, keep only `TILT_XSPEC` and
  `TILT_FIT` in `[WorkFlow] actions`, and run it on the corrected files. That table is marked
  `measured_on_corrected_stack`, and `apply_tilt_correction.py` refuses it.
- `apply_tilt_correction.py` also refuses a file whose history shows the correction, and a `corrected_dir` that is the
  input directory.
- **Mock test.** The run used 276 non-redundant baselines at 120–180 MHz and LST 4–8 h, with an injected d of 7.1′ rms
  (up to 11.1′ in the fitted region), run as the makeflow runs the scripts:
  - The table recovers d to 0.08′ E and 0.10′ N rms (at most 0.36′).
  - The corrected files equal the input ee times the correction to a relative 1.3e-7.
  - Refitting the corrected mock leaves 0.05′ rms.

  Not yet run on H6C data.

A sky model built from the corrected stack needs no tip-tilt correction of its own.
