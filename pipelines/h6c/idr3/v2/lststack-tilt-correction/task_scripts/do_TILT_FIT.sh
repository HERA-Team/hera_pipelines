#! /bin/bash
set -euo pipefail

# Runs lststack_tilt_correction.ipynb once, on every baseline's cross-spectrum sums: fits the stack's ee - nn tip-tilt
# d(nu, LST) and writes the correction table [TILT_OPTS] outdir/table_name for APPLY_TILT_CORRECTION.

src_dir="$(dirname "$0")"

# the first input file, which only names the run in the log
fn=${1}
toml_file=${2}
nb_template_dir=${3}
nb_output_repo=${4}

# read relevant variables from TOML
{
    IFS= read -r tilt_outdir
    IFS= read -r table
} < <(
    python3 -c 'import os, toml
opts = toml.load("'"$toml_file"'")["TILT_OPTS"]
print(opts["outdir"])
print(os.path.join(opts["outdir"], opts["table_name"]))'
)

mkdir -p "${tilt_outdir}"

# export necessary environment variables to be read by notebook
export TOML_FILE=${toml_file}
echo "Fitting the ee - nn tip-tilt of the stack containing ${fn} with settings specified in ${TOML_FILE}"

# The notebook parallelizes over windows. Limit BLAS to one thread per worker.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1

# Execute jupyter notebook
nb_outfile="${tilt_outdir}/lststack_tilt_correction.html"
jupyter nbconvert --output=${nb_outfile} \
--to html \
--ExecutePreprocessor.timeout=-1 \
--execute ${nb_template_dir}/lststack_tilt_correction.ipynb
echo Finished running LST-stack tip-tilt correction notebook at $(date)

if [ ! -f "${table}" ]; then
    echo "${table} was not written" >&2
    exit 1
fi

# Create symlink in notebook repo for web viewing
nb_dest_dir="${nb_output_repo}/lststack_tilt_correction"
mkdir -p "${nb_dest_dir}"
ln -sf "$(realpath "${nb_outfile}")" "${nb_dest_dir}/$(basename "${nb_outfile}")"

# Rebuild notebook index
nb_index_script="${src_dir}/../../analysis/task_scripts/build_notebook_index.py"
python "${nb_index_script}" "${nb_dest_dir}"
