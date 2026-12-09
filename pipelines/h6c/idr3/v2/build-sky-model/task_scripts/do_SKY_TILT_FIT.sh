#! /bin/bash
set -e

# Runs sky_model_tilt_correction.ipynb once, on every baseline's cross-spectrum sums: fits the sky model's ee - nn
# relative tip-tilt d(nu, LST) and writes the correction table that corner_return_2int.py applies. The notebook
# reads its configuration from the toml ([SKY_TILT_OPTS]).

src_dir="$(dirname "$0")"
source ${src_dir}/_common.sh

# Positional args (must match build_sky_model.toml [SKY_TILT_FIT])
fn=${1}
toml_file=${2}
nb_template_dir=${3}
nb_output_repo=${4}

tilt_outdir=$(python -c "import toml; print(toml.load('${toml_file}')['SKY_TILT_OPTS']['outdir'])")
mkdir -p ${tilt_outdir}
echo "Fitting the sky model's ee - nn tilt (run once; started by ${fn})"

# Env vars consumed by the notebook
export TOML_FILE=${toml_file}

nb_outfile=${tilt_outdir}/sky_model_tilt_correction.html
jupyter nbconvert --output=${nb_outfile} \
    --to html \
    --ExecutePreprocessor.timeout=-1 \
    --execute ${nb_template_dir}/sky_model_tilt_correction.ipynb
echo "Finished sky_model_tilt_correction notebook at $(date)"

# Check that the table was written
table=$(python -c "import os, toml; o = toml.load('${toml_file}')['SKY_TILT_OPTS']; print(os.path.join(o['outdir'], o['table_name']))")
if [ ! -f "${table}" ]; then
    echo "${table} was not written" >&2
    exit 1
fi

# Symlink HTML into nb_output_repo and rebuild the notebook index
nb_dest_dir="${nb_output_repo}/sky_model_tilt_correction"
mkdir -p "${nb_dest_dir}"
ln -sf "$(realpath "${nb_outfile}")" "${nb_dest_dir}/$(basename "${nb_outfile}")"
nb_index_script="${src_dir}/../../analysis/task_scripts/build_notebook_index.py"
python "${nb_index_script}" "${nb_dest_dir}"
