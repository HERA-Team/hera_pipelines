#! /bin/bash
set -euo pipefail

# Removes the ee - nn tip-tilt from one baseline of an LST stack (and its .FR0filt file, if there is one), writing the
# corrected files to [TILT_OPTS] corrected_dir (apply_tilt_correction.py).

src_dir="$(dirname "$0")"

fn=${1}
toml_file=${2}
infile="$(cd "$(dirname "$fn")" && pwd)/$(basename "$fn")"

echo "Removing the ee - nn tip-tilt from ${infile} with settings specified in ${toml_file}"
python ${src_dir}/apply_tilt_correction.py ${infile} ${toml_file}
echo "Finished apply_tilt_correction.py for ${infile} at $(date)"
