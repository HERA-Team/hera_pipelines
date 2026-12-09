import os
import glob
import re
import hashlib
import argparse
import numpy as np
import toml
from scipy import constants
from hera_cal import io

# This is the reverse of post-lstbin/corner_turn.py: it gathers the per-baseline sky-model
# files (one cross baseline per file, all LST bins) back into all-baseline files that each
# contain a small number of integrations (INTS_PER_OUTPUT_FILE, default 2), suitable for
# calibrating single data files.
#
# Parallelism: this script is invoked once per obsid (per input single-baseline file). It
# uses this file's index among all input files to pick a round-robin subset of the output
# time-chunks to produce, so that across all obsid jobs every chunk is produced exactly once.
#
# ee - nn tilt correction (v2): if [SKY_TILT_OPTS] apply_tilt_correction is set, each output chunk's ee
# visibilities are multiplied by exp(-i kappa b.d(nu, LST)), kappa = 2 pi nu / c, b = the file's uvw (E, N), with
# d the sky model's ee - nn relative tip-tilt from sky_model_tilt_correction.ipynb's table. This moves the model's
# ee sky onto its nn sky; it is the same as multiplying the ee gains of any data calibrated against the uncorrected
# model by exp(-i kappa x_a.d). With ee_share < 1, a fraction (1 - ee_share) of the correction goes to nn instead,
# with the opposite sign. Cross-polarizations and autocorrelations are not changed.

parser = argparse.ArgumentParser()
parser.add_argument("this_file", help="one input single-baseline LST-stack file; used to index into the round-robin over output time-chunks")
parser.add_argument("toml_file", help="path to the build_sky_model toml")
args = parser.parse_args()

# --- read config (lowercase toml keys, matching house style; the notebook uppercases them) ---
config = toml.load(args.toml_file)
MODEL_SUFFIX = config['SKY_MODEL_OPTS']['model_suffix']
ct_opts = config['CORNER_TURN_OPTS']
# all-baseline output files go to CORNER_TURN_OPTS:outdir (default: next to the per-baseline models, as in v1)
OUTDIR = ct_opts.get('outdir', config['SKY_MODEL_OPTS']['outdir'])
FNAME_FORMAT = ct_opts['fname_format']
INTS_PER_OUTPUT_FILE = int(ct_opts['ints_per_output_file'])
tilt_opts = config.get('SKY_TILT_OPTS', {})
APPLY_TILT_CORRECTION = bool(tilt_opts.get('apply_tilt_correction', False))
EE_SHARE = float(tilt_opts.get('ee_share', 1.0))

os.makedirs(OUTDIR, exist_ok=True)
model_dir = os.path.join(config['SKY_MODEL_OPTS']['outdir'], 'single_baseline_files')  # where the notebook wrote the models

# --- discover sibling input files (for the round-robin index) and the per-baseline sky models ---
this_file = os.path.abspath(args.this_file)
indir = os.path.dirname(this_file)
basename = os.path.basename(this_file)
match = re.search(r'baseline\.(\d+)_(\d+)', basename)
if match is None:
    raise ValueError(f'Could not parse baseline from {basename}')
ap_str = f'{match.group(1)}_{match.group(2)}'
bl_glob_name = basename.replace(f'baseline.{ap_str}', 'baseline.*')

input_glob = os.path.join(indir, bl_glob_name)
all_input_files = sorted(os.path.abspath(f) for f in glob.glob(input_glob))
model_glob = os.path.join(model_dir, bl_glob_name.replace('.uvh5', MODEL_SUFFIX))
all_model_files = sorted(os.path.abspath(f) for f in glob.glob(model_glob))

if this_file not in all_input_files:
    raise ValueError(f'{this_file} not found in glob {input_glob}')
if len(all_model_files) == 0:
    print(f'No sky-model files ({model_glob}) found; nothing to corner-turn.')
    raise SystemExit(0)

# --- define the output time-chunking from the (shared) LST-bin grid ---
# Chunk into INTS_PER_OUTPUT_FILE consecutive LST bins. If the bin count isn't divisible, the
# trailing remainder (e.g. a lone final integration) is absorbed into the last full chunk rather
# than written as its own short file, so every output file has at least INTS_PER_OUTPUT_FILE bins.
# (All single-baseline files share this LST grid.)
times = np.unique(io.HERAData(all_model_files[0]).times)
n_full = len(times) // INTS_PER_OUTPUT_FILE
chunk_starts = [i * INTS_PER_OUTPUT_FILE for i in range(n_full)]
chunks = [times[s:s + INTS_PER_OUTPUT_FILE] for s in chunk_starts]
remainder = times[n_full * INTS_PER_OUTPUT_FILE:]
if len(remainder) > 0:
    if chunks:
        chunks[-1] = np.concatenate([chunks[-1], remainder])
    else:
        chunks, chunk_starts = [remainder], [0]  # fewer total bins than INTS_PER_OUTPUT_FILE
n_chunks = len(chunks)

# Reference JD for output filenames: start at the lowest JD in the single-baseline files and
# increment by the bin cadence, so files sort monotonically by LST even if the coverage wraps
# through 0/2pi. (match_times reads the true LSTs from each file's metadata, not the filename.)
jd0 = float(times[0])
dt_days = float(np.median(np.diff(times)))

# --- the ee - nn tilt correction table (sky_model_tilt_correction.ipynb) ---
def tilt_at(table, lsts_h, freqs):
    """The correction d [time, freq, (E, N)] in radians at the given LSTs (h) and frequencies (Hz): linear in LST
    between the table's rows (periodic in 24 h), then linear in frequency between its columns, holding the end
    values beyond them (the FM band, between the table's low and high runs of frequencies, is interpolated across;
    the model is flagged there). The table is the smooth correction on a fine grid (2.5 min, 0.25 MHz)."""
    L, F, D = table['lst_h'], table['freqs'], table['d']
    out = np.zeros((len(lsts_h), len(freqs), 2))
    for k in range(2):
        DL = np.stack([np.interp(lsts_h, L, D[:, f, k], period=24) for f in range(len(F))], 1)  # [time, table freq]
        out[..., k] = np.stack([np.interp(freqs, F, DL[t]) for t in range(len(lsts_h))])
    return out


def apply_tilt_correction(uvd, table, ee_share):
    """Multiply ee by exp(-i ee_share kappa b.d) and nn by exp(+i (1 - ee_share) kappa b.d), in place."""
    pols = list(uvd.get_pols())
    lsts_h, t_index = np.unique(uvd.lst_array * 12 / np.pi, return_inverse=True)
    d = tilt_at(table, lsts_h, uvd.freq_array.ravel())[t_index.ravel()]               # [blt, freq, 2]
    kappa = 2 * np.pi * uvd.freq_array.ravel() / constants.c
    phase = kappa[None, :] * (uvd.uvw_array[:, 0, None] * d[..., 0] + uvd.uvw_array[:, 1, None] * d[..., 1])
    assert uvd.data_array.ndim == 3, 'expects (Nblts, Nfreqs, Npols) data arrays'
    uvd.data_array[:, :, pols.index('ee')] *= np.exp(-1j * ee_share * phase).astype(uvd.data_array.dtype)
    if ee_share != 1:
        uvd.data_array[:, :, pols.index('nn')] *= np.exp(1j * (1 - ee_share) * phase).astype(uvd.data_array.dtype)
    return np.abs(d).max()


if APPLY_TILT_CORRECTION:
    TABLE_FILE = os.path.join(tilt_opts['outdir'], tilt_opts['table_name'])
    with open(TABLE_FILE, 'rb') as f:
        table_sha256 = hashlib.sha256(f.read()).hexdigest()
    TILT_TABLE = dict(np.load(TABLE_FILE))
    print(f'Applying the ee - nn tilt correction from {TABLE_FILE} (sha256 {table_sha256[:12]}), ee_share = {EE_SHARE}')

# --- round-robin assignment of chunks to this obsid ---
this_index = all_input_files.index(this_file)
n_jobs = len(all_input_files)
assigned = [(ci, chunk) for ci, chunk in enumerate(chunks) if ci % n_jobs == this_index]
if len(assigned) == 0:
    print(f'No output chunks assigned to index {this_index} of {n_jobs}; nothing to do.')
    raise SystemExit(0)
print(f'This file is index {this_index} of {n_jobs}; producing {len(assigned)} of {n_chunks} output chunk(s).')

# --- read every sky-model file once, restricted to the union of this job's assigned times ---
union_times = np.unique(np.concatenate([chunk for _, chunk in assigned]))
print(f'Reading {len(all_model_files)} sky-model files at {len(union_times)} times...')
hd = io.HERAData(all_model_files)
hd.read(times=union_times, axis='blt')

add_to_history = '\nProduced from per-baseline sky-model files with corner_return_2int.py.'
if APPLY_TILT_CORRECTION:
    add_to_history += (f'\nee - nn tilt correction applied: ee x exp(-i {EE_SHARE} kappa b.d), nn x exp(+i '
                       f'{1 - EE_SHARE} kappa b.d), d from {TABLE_FILE} (sha256 {table_sha256}).')

# --- write one all-baseline file per assigned chunk ---
for ci, chunk in assigned:
    hd_chunk = hd.select(inplace=False, times=chunk)
    if APPLY_TILT_CORRECTION:
        dmax = apply_tilt_correction(hd_chunk, TILT_TABLE, EE_SHARE)
        print(f'\tchunk {ci}: ee - nn tilt correction applied (|d| up to {np.degrees(dmax) * 60:.2f} arcmin)')
    file_jd = jd0 + chunk_starts[ci] * dt_days  # monotonic reference JD for the filename
    outfile = os.path.join(OUTDIR, FNAME_FORMAT.format(jd=file_jd, chunk=ci))
    hd_chunk.history += add_to_history
    print(f'\tWriting chunk {ci} ({len(chunk)} integrations) to {outfile}')
    hd_chunk.write_uvh5(outfile, clobber=True)

print(f'Finished corner-returning {len(assigned)} chunk(s).')
