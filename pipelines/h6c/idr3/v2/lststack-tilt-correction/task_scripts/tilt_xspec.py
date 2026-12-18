"""Cross-spectrum sums of one LST-stacked baseline, the input to lststack_tilt_correction.ipynb (TILT_FIT).

The stack's ee sky sits at a small angle d(nu, LST) from its nn sky: abscal's per-polarization tip-tilt error,
averaged over nights. A shift of the ee sky by d multiplies V_ee by exp(+i kappa b.d), kappa = 2 pi nu / c, so every
source in V_ee V_nn^* carries the same phase ramp across baselines b. For one baseline's stacked file this computes,
per LST bin (lst_bin_hours wide, on a grid starting at 0 h) and per group of xspec_navg channels,

    X = sum_t w V_ee V_nn^*,    W = sum_t w,

with w = min(nsamples_ee, nsamples_nn) where neither polarization is flagged, else 0, so samples with no data (which
the stack only inpainted) carry no weight.

Writes <TILT_OPTS:outdir>/xspec/<input basename>.tilt_xspec.npz with X [lst bin, channel] (complex64), W (float32),
freqs (centres of the channel groups, Hz), lst_edges (h), uvw (m; the file's uvw_array, the vector
apply_tilt_correction.py corrects with), antpair, navg, input_file and input_tilt_corrected (whether the input file
has had the correction applied already). Writes nothing for autocorrelations or for baselines shorter than
min_bl_length.

Usage:
    python tilt_xspec.py <stacked file> <toml_file>
"""

import argparse
import os
import re
import sys

import numpy as np
import toml
from hera_cal import io

# apply_tilt_correction.py writes this into the history of every file it corrects
TILT_CORRECTION_MARKER = 'ee - nn tip-tilt correction applied'

# the name of a final single-baseline LST-stacked file, as single_baseline_lst_stack_and_reinpaint.ipynb writes it
STACK_FILE_RE = re.compile(r'^zen\.LST\.baseline\.(\d+)_(\d+)\.sum\.uvh5$')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("infile", help="a final LST-stacked file, zen.LST.baseline.<ant1>_<ant2>.sum.uvh5")
    parser.add_argument("toml_file", help="path to lststack_tilt_correction.toml")
    args = parser.parse_args()

    match = STACK_FILE_RE.match(os.path.basename(args.infile))
    if match is None:
        sys.exit(f'{args.infile} is not a final LST-stacked file (zen.LST.baseline.<ant1>_<ant2>.sum.uvh5).')
    if match[1] == match[2]:
        print(f'{args.infile} is an autocorrelation; nothing to do.')
        return

    opts = toml.load(args.toml_file)['TILT_OPTS']
    xspec_dir = os.path.join(opts['outdir'], 'xspec')
    min_bl_length = float(opts['min_bl_length'])
    lst_bin_hours = float(opts['lst_bin_hours'])
    navg = int(opts['xspec_navg'])
    f_lo, f_hi = (f * 1e6 for f in opts['xspec_freq_range'])

    hd = io.HERAData(args.infile)
    data, flags, nsamples = hd.read(polarizations=['ee', 'nn'])
    antpair = next(bl[:2] for bl in data if bl[2] == 'ee')
    uvw = np.asarray(hd.uvw_array[0], dtype=float)
    if np.hypot(uvw[0], uvw[1]) < min_bl_length:
        print(f'{antpair}: |b| = {np.hypot(uvw[0], uvw[1]):.1f} m < {min_bl_length} m; nothing to do.')
        return
    input_tilt_corrected = TILT_CORRECTION_MARKER in hd.history

    # channel groups of navg channels within [f_lo, f_hi)
    c0, c1 = np.searchsorted(hd.freqs, f_lo), np.searchsorted(hd.freqs, f_hi)
    c1 = c0 + (c1 - c0) // navg * navg
    freqs = hd.freqs[c0:c1].reshape(-1, navg).mean(1)

    ee, nn = data[antpair + ('ee',)][:, c0:c1], data[antpair + ('nn',)][:, c0:c1]
    w = np.where(flags[antpair + ('ee',)][:, c0:c1] | flags[antpair + ('nn',)][:, c0:c1], 0.0,
                 np.minimum(nsamples[antpair + ('ee',)][:, c0:c1], nsamples[antpair + ('nn',)][:, c0:c1])).astype(float)
    ok = np.isfinite(ee) & np.isfinite(nn)
    w[~ok | ~np.isfinite(w) | (w <= 0)] = 0
    xp = w * np.where(ok, ee, 0) * np.where(ok, nn, 0).conj()

    n_bins = int(round(24 / lst_bin_hours))
    lst_edges = np.arange(n_bins + 1) * lst_bin_hours
    bin_index = np.floor((hd.lsts * 12 / np.pi % 24) / lst_bin_hours).astype(int) % n_bins
    X = np.zeros((n_bins, len(freqs)), np.complex64)
    W = np.zeros((n_bins, len(freqs)), np.float32)
    for k in np.unique(bin_index):
        rows = bin_index == k
        X[k] = xp[rows].sum(0).reshape(-1, navg).sum(1)
        W[k] = w[rows].sum(0).reshape(-1, navg).sum(1)

    os.makedirs(xspec_dir, exist_ok=True)
    outfile = os.path.join(xspec_dir, os.path.basename(args.infile).replace('.uvh5', '.tilt_xspec.npz'))
    np.savez_compressed(outfile, X=X, W=W, freqs=freqs, lst_edges=lst_edges, uvw=uvw, antpair=np.array(antpair),
                        navg=navg, input_file=os.path.abspath(args.infile), input_tilt_corrected=input_tilt_corrected)
    print(f'{antpair}: |b| = {np.hypot(uvw[0], uvw[1]):.1f} m, {(W.sum(1) > 0).sum()} LST bins with weight, '
          f'{len(freqs)} channels of {navg}{", input already tilt-corrected" if input_tilt_corrected else ""}; '
          f'wrote {outfile}')


if __name__ == "__main__":
    main()
