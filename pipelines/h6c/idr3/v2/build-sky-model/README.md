# build-sky-model v2: the H6C sky model with its ee − nn tip-tilt removed

v1 builds the abscal/skycal sky model from the H6C LST stack: a 2D DPSS fit per baseline
(`single_baseline_sky_model_2D_filter.ipynb`), then a reverse corner turn into all-baseline files of 2
integrations (`corner_return_2int.py`). v2 is the same, plus a correction of the model's ee sky against its nn
sky.

**Why.** Abscal's ee − nn tip-tilt error, averaged over the stacked nights, leaves the stack's ee sky shifted from
its nn sky by an angle d(ν, LST). The shift is up to ~25′ below the FM band, ~12′ at 108–166 MHz and ≲ 1.5′ above.
Calibrating against the model copies the shift into the data, where it leaks pI into pQ. The correction is
measured from the model itself, so it needs no gains, no antenna set and no choice of nights.

**Workflow** (`build_sky_model.toml`):

| Action | Runs | Does |
|---|---|---|
| `BUILD_SKY_MODEL` | per baseline | as v1 |
| `SKY_TILT_XSPEC` | per baseline | `sky_tilt_xspec.py`: sums X = Σ_t w V_ee V_nn* of the baseline's sky model per 0.25 h LST bin; ~20 s and ~0.2 MB per baseline |
| `SKY_TILT_FIT` | once | `sky_model_tilt_correction.ipynb` (hera_notebook_templates): fits d from the phase ramp that X carries across baselines, in 2 MHz windows per LST bin; smooths it jointly in LST and frequency (DPSS as in smooth_cal: 1.5 h, 150 ns) and tabulates it every 2.5 min and 0.25 MHz; writes the table `SKY_TILT_OPTS:outdir/table_name` |
| `CORNER_RETURN_2INT` | per input file (round robin) | as v1; if `apply_tilt_correction`, multiplies each chunk's ee by exp(−iκ b·d), with κ = 2πν/c and b the baseline's uvw |

**Settings** are in `[SKY_TILT_OPTS]`. The LST smoothing keeps periods ≥ 1.5 h (`dpss_lst_scale_hours`). In the
H6C test, held-out LST bins more than 1 h from the stack's ends are predicted as well as by interpolating between
bins above the FM band (0.25′ vs 0.27–0.29′ rms) and better below it (0.32/0.55′ vs 0.66/0.82′ E/N), and the table
has > 1000× less power beyond 500 ns of delay and beyond 2 cycles per LST hour than linear interpolation between
bins would give. Within 1 h of the stack's ends it predicts held-out bins worse (0.55/0.68′ vs 0.22/0.32′ above the
FM band); shorter scales are worse still there. Two edge cases:
- LST bins where the model is thin (< 30% of the median weight, at the stack's ends) don't enter the fit. Beyond
  the fitted bins the correction rolls off to zero as cos² over 1.5 h (`lst_edge_taper_hours`), so the thin bins
  next to them are partly corrected. That helps on average, but where the shift keeps changing past the last
  fitted bin (H6C: below the FM band at 15.5–16.5 h) the rolled-off value can have the wrong sign. Lowering
  `min_lst_weight_frac` to ~0.05 fits those bins instead.
- The whole band is corrected. The FM band, which the model flags, splits the 2 MHz windows into a low run
  (48–88 MHz) and a high run (108–230 MHz), each smoothed on its own; the correction is interpolated across the gap
  and holds its end values beyond the band's ends. Below the FM band the shift is up to ~25′; in the H6C
  test, the gains follow its LST structure there but differ from its constant level by a few arcmin, and no pulsar
  check has been made below the gap.

`ee_share = 0.5` splits the correction between ee and nn. That leaves pI where it is instead of moving the ee sky
onto the nn sky.

**Reusing v1's per-baseline models.** Remove `BUILD_SKY_MODEL` from `[WorkFlow]` and point `SKY_MODEL_OPTS:outdir`
at v1's directory. The remaining steps only read it, and write to `CORNER_TURN_OPTS:outdir` and
`SKY_TILT_OPTS:outdir`.

**Equivalent gain correction.** Data already calibrated against the v1 model can be corrected instead, by
multiplying their ee gains by exp(−iκ x_a·d) at each antenna position x_a. This gives the same result as
recalibrating against the v2 model.
