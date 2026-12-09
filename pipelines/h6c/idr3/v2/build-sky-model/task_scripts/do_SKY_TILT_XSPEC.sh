#! /bin/bash
set -e

# Cross-spectrum sums (ee x nn*) of one baseline's sky model, per LST bin, for the ee - nn tilt fit
# (sky_tilt_xspec.py; read by sky_model_tilt_correction.ipynb in SKY_TILT_FIT).

src_dir="$(dirname "$0")"
source ${src_dir}/_common.sh

# Positional args (must match build_sky_model.toml [SKY_TILT_XSPEC])
fn=${1}
toml_file=${2}

outdir=$(cd "$(dirname "$fn")" && pwd)
cross_file="$outdir/$(basename "$fn")"

echo "Cross-spectrum sums of the sky model of ${cross_file}"
python ${src_dir}/sky_tilt_xspec.py ${cross_file} ${toml_file}
echo "Finished sky_tilt_xspec.py for ${fn} at $(date)"
