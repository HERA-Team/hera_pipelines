#! /bin/bash
set -euo pipefail

# Cross-spectrum sums (ee x nn*) of one baseline of an LST stack, per LST bin, for the ee - nn tip-tilt fit
# (tilt_xspec.py; read by lststack_tilt_correction.ipynb in TILT_FIT).

src_dir="$(dirname "$0")"

fn=${1}
toml_file=${2}
infile="$(cd "$(dirname "$fn")" && pwd)/$(basename "$fn")"

echo "Cross-spectrum sums of ${infile} with settings specified in ${toml_file}"
python ${src_dir}/tilt_xspec.py ${infile} ${toml_file}
echo "Finished tilt_xspec.py for ${infile} at $(date)"
