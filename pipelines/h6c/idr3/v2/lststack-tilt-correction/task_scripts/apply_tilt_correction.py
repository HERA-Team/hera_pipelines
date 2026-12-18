"""Remove the relative ee - nn tip-tilt from one baseline of an LST stack (APPLY_TILT_CORRECTION).

Reads the table [TILT_OPTS] outdir/table_name that lststack_tilt_correction.ipynb (TILT_FIT) fitted to this stack:
d(nu, LST), the angle (east, north; radians) of the stack's ee sky from its nn sky. With kappa = 2 pi nu / c,
b = x_j - x_i (east, north; the file's uvw_array) and s = [TILT_OPTS] ee_share, it multiplies

    V_ee by exp(-i s kappa b.d),    V_nn by exp(+i (1 - s) kappa b.d),

so V_ee V_nn^* loses the whole ramp. d is interpolated from the table at the file's LSTs and frequencies: linearly in
LST (periodic in 24 h), then linearly in frequency, holding the end values. en, ne, flags and nsamples are unchanged,
and so are autocorrelations (b = 0).

Writes the file, and its .FR0filt sibling if there is one, under the same name in [TILT_OPTS] corrected_dir, with a
history line naming the table and its sha256. Refuses a table fitted to an already-corrected stack and an input file
that has been corrected already.

Usage:
    python apply_tilt_correction.py <stacked file> <toml_file>
"""

import argparse
import hashlib
import os
import sys

import numpy as np
import scipy.constants
import toml
from pyuvdata import UVData

from tilt_xspec import STACK_FILE_RE, TILT_CORRECTION_MARKER


def tilt_at(table, lsts_h, freqs):
    '''The shift d [LST, freq, (E, N)] in radians at LSTs lsts_h (h) and frequencies freqs (Hz): linear in LST between
    the table's rows (periodic in 24 h), then linear in frequency between its columns, holding the end values.'''
    out = np.zeros((len(lsts_h), len(freqs), 2))
    for k in range(2):
        d_lst = np.stack([np.interp(lsts_h, table['lst_h'], table['d'][:, j, k], period=24)
                          for j in range(len(table['freqs']))], 1)  # [LST, table freq]
        out[..., k] = np.stack([np.interp(freqs, table['freqs'], row) for row in d_lst])
    return out


def correct_file(infile, outfile, table, ee_share, history_line):
    '''Applies the correction to infile and writes outfile. Returns the largest |d| (arcmin) and the largest ee phase
    change (rad) over the file's samples.'''
    uvd = UVData()
    uvd.read(infile)
    if TILT_CORRECTION_MARKER in uvd.history:
        sys.exit(f'{infile} has had the ee - nn tip-tilt correction applied already.')
    pols = list(uvd.get_pols())
    ee, nn = pols.index('ee'), pols.index('nn')

    lsts_h, lst_index = np.unique(uvd.lst_array * 12 / np.pi % 24, return_inverse=True)
    d = tilt_at(table, lsts_h, uvd.freq_array)[lst_index.ravel()]                           # [blt, freq, (E, N)]
    phase = 2 * np.pi * uvd.freq_array / scipy.constants.c * np.einsum('tfk,tk->tf', d, uvd.uvw_array[:, :2])

    dtype = uvd.data_array.dtype
    uvd.data_array[:, :, ee] *= np.exp(-1j * ee_share * phase).astype(dtype)
    if ee_share != 1:
        uvd.data_array[:, :, nn] *= np.exp(1j * (1 - ee_share) * phase).astype(dtype)
    uvd.history = history_line + uvd.history

    # write beside the output and rename, so an interrupted job leaves no file under the final name
    partial = os.path.join(os.path.dirname(outfile), f'.{os.path.basename(outfile)}.partial')
    uvd.write_uvh5(partial, clobber=True)
    os.replace(partial, outfile)
    return np.degrees(np.hypot(d[..., 0], d[..., 1]).max()) * 60, ee_share * np.abs(phase).max()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("infile", help="a final LST-stacked file, zen.LST.baseline.<ant1>_<ant2>.sum.uvh5")
    parser.add_argument("toml_file", help="path to lststack_tilt_correction.toml")
    args = parser.parse_args()

    infile = os.path.abspath(args.infile)
    if STACK_FILE_RE.match(os.path.basename(infile)) is None:
        sys.exit(f'{infile} is not a final LST-stacked file (zen.LST.baseline.<ant1>_<ant2>.sum.uvh5).')

    opts = toml.load(args.toml_file)['TILT_OPTS']
    table_file = os.path.join(opts['outdir'], opts['table_name'])
    corrected_dir = opts['corrected_dir']
    ee_share = float(opts.get('ee_share', 1.0))
    if not 0 <= ee_share <= 1:
        sys.exit('ee_share must be between zero and one.')
    if os.path.realpath(corrected_dir) == os.path.realpath(os.path.dirname(infile)):
        sys.exit(f'[TILT_OPTS] corrected_dir is the directory of {infile}: the corrected files would replace it.')

    with open(table_file, 'rb') as f:
        table_sha256 = hashlib.sha256(f.read()).hexdigest()
        f.seek(0)
        with np.load(f) as arrays:
            table = dict(arrays)
    for key in ('freqs', 'lst_h'):
        axis = table[key]
        if axis.ndim != 1 or not len(axis) or not np.isfinite(axis).all() or np.any(np.diff(axis) <= 0):
            sys.exit(f'Invalid {key} grid in {table_file}.')
    if (table['d'].shape != (len(table['lst_h']), len(table['freqs']), 2)
            or not np.isfinite(table['d']).all()):
        sys.exit(f'Invalid tilt array in {table_file}.')
    if table.get('measured_on_corrected_stack', False):
        sys.exit(f'{table_file} was measured on an already-corrected stack, so it holds only the residual shift.')
    history_line = (f'{TILT_CORRECTION_MARKER} by apply_tilt_correction.py: ee x exp(-i {ee_share:g} kappa b.d), '
                    f'nn x exp(+i {1 - ee_share:g} kappa b.d), kappa = 2 pi nu / c, b = uvw (east, north), '
                    f'd from {table_file} (sha256 {table_sha256}).\n')

    os.makedirs(corrected_dir, exist_ok=True)
    fr0_file = infile.replace('.sum.uvh5', '.sum.FR0filt.uvh5')
    for f in [infile] + ([fr0_file] if os.path.exists(fr0_file) else []):
        outfile = os.path.join(corrected_dir, os.path.basename(f))
        if os.path.exists(outfile) and os.path.samefile(f, outfile):
            sys.exit(f'Output would overwrite input {f}.')
        max_d, max_phase = correct_file(f, outfile, table, ee_share, history_line)
        print(f'{os.path.basename(f)}: |d| up to {max_d:.2f} arcmin, |ee phase change| up to {max_phase:.3f} rad; '
              f'wrote {outfile}')


if __name__ == "__main__":
    main()
