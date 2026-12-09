import os
import re
import argparse
import numpy as np
import toml
from hera_cal import io

# Cross-spectrum sums of one baseline's sky model, the input to sky_model_tilt_correction.ipynb.
#
# The LST-stacked sky model's ee sky sits at a small angular offset d(nu, LST) from its nn sky (the nights' mean
# ee - nn abscal tip-tilt error). A shift of the ee sky by d multiplies V_ee by exp(+i kappa b.d), kappa = 2 pi nu / c,
# so every source in V_ee V_nn^* carries the same phase ramp across baselines b. For one baseline's sky model this
# computes, per LST bin (lst_bin_hours wide, on a grid starting at 0 h) and per group of xspec_navg channels,
#     X = sum_t w V_ee V_nn^*,    W = sum_t w,
# with w = min(nsamples_ee, nsamples_nn) where neither polarization is flagged, else 0 (so pixels with no samples,
# which the model only interpolates, carry no weight). The notebook fits d to X across all baselines.
#
# Writes <SKY_TILT_OPTS:outdir>/xspec/<input basename>.tilt_xspec.npz with X [lst bin, channel] (complex64),
# W (float32), freqs (centres of the channel groups, Hz), lst_edges (h), uvw (m; the file's uvw_array, which is also
# the vector corner_return_2int.py patches with), antpair, navg and model_file. Writes nothing for
# autocorrelations, for baselines shorter than min_bl_length, and for baselines the sky-model notebook skipped.

parser = argparse.ArgumentParser()
parser.add_argument("this_file", help="one input single-baseline LST-stack file (the sky model of its baseline is read)")
parser.add_argument("toml_file", help="path to the build_sky_model toml")
args = parser.parse_args()

config = toml.load(args.toml_file)
MODEL_DIR = os.path.join(config['SKY_MODEL_OPTS']['outdir'], 'single_baseline_files')
MODEL_SUFFIX = config['SKY_MODEL_OPTS']['model_suffix']
tilt_opts = config['SKY_TILT_OPTS']
XSPEC_DIR = os.path.join(tilt_opts['outdir'], 'xspec')
MIN_BL_LENGTH = float(tilt_opts['min_bl_length'])
LST_BIN_HOURS = float(tilt_opts['lst_bin_hours'])
NAVG = int(tilt_opts['xspec_navg'])
F_LO, F_HI = (f * 1e6 for f in tilt_opts['xspec_freq_range'])

basename = os.path.basename(args.this_file)
match = re.search(r'baseline\.(\d+)_(\d+)', basename)
if match is None:
    raise ValueError(f'Could not parse baseline from {basename}')
if match.group(1) == match.group(2):
    print(f'{basename} is an autocorrelation; nothing to do.')
    raise SystemExit(0)
model_file = os.path.join(MODEL_DIR, basename.replace('.uvh5', MODEL_SUFFIX))
if not os.path.exists(model_file):
    print(f'No sky model {model_file} (skipped by the sky-model notebook); nothing to do.')
    raise SystemExit(0)

hd = io.HERAData(model_file)
data, flags, nsamples = hd.read(polarizations=['ee', 'nn'])
antpair = next(bl[:2] for bl in data if bl[2] == 'ee')
uvw = np.asarray(hd.uvw_array[0], dtype=float)
if np.hypot(uvw[0], uvw[1]) < MIN_BL_LENGTH:
    print(f'{antpair}: |b| = {np.hypot(uvw[0], uvw[1]):.1f} m < {MIN_BL_LENGTH} m; nothing to do.')
    raise SystemExit(0)

# channel groups of NAVG channels within [F_LO, F_HI)
c0, c1 = np.searchsorted(hd.freqs, F_LO), np.searchsorted(hd.freqs, F_HI)
c1 = c0 + (c1 - c0) // NAVG * NAVG
freqs = hd.freqs[c0:c1].reshape(-1, NAVG).mean(1)

ee, nn = data[antpair + ('ee',)][:, c0:c1], data[antpair + ('nn',)][:, c0:c1]
w = np.where(flags[antpair + ('ee',)][:, c0:c1] | flags[antpair + ('nn',)][:, c0:c1], 0.0,
             np.minimum(nsamples[antpair + ('ee',)][:, c0:c1], nsamples[antpair + ('nn',)][:, c0:c1])).astype(float)
ok = np.isfinite(ee) & np.isfinite(nn)
w[~ok] = 0
xp = w * np.where(ok, ee, 0) * np.where(ok, nn, 0).conj()

n_bins = int(round(24 / LST_BIN_HOURS))
lst_edges = np.arange(n_bins + 1) * LST_BIN_HOURS
bin_index = np.floor((hd.lsts * 12 / np.pi % 24) / LST_BIN_HOURS).astype(int) % n_bins
X = np.zeros((n_bins, len(freqs)), np.complex64)
W = np.zeros((n_bins, len(freqs)), np.float32)
for k in np.unique(bin_index):
    rows = bin_index == k
    X[k] = xp[rows].sum(0).reshape(-1, NAVG).sum(1)
    W[k] = w[rows].sum(0).reshape(-1, NAVG).sum(1)

os.makedirs(XSPEC_DIR, exist_ok=True)
outfile = os.path.join(XSPEC_DIR, basename.replace('.uvh5', '.tilt_xspec.npz'))
np.savez_compressed(outfile, X=X, W=W, freqs=freqs, lst_edges=lst_edges, uvw=uvw, antpair=np.array(antpair),
                    navg=NAVG, model_file=model_file)
print(f'{antpair}: |b| = {np.hypot(uvw[0], uvw[1]):.1f} m, {(W.sum(1) > 0).sum()} LST bins with weight, '
      f'{len(freqs)} channels of {NAVG}; wrote {outfile}')
