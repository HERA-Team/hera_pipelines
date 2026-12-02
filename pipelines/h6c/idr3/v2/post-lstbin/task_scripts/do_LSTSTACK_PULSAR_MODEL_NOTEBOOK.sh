#!/bin/bash
set -euo pipefail

# One fit per post-LST-bin run. The first input names the directory and stack variant.
fn=$1
export TOML_FILE=$2
nb_template_dir=$3
nb_output_repo=$4
export MAX_WORKERS=$5

if [[ "$(basename "$fn")" =~ ^zen\.LST\.baseline\.[0-9]+_[0-9]+\.(sum(\.FR0filt)?\.uvh5)$ ]]; then
    export LST_STACK_GLOB="zen.LST.baseline.*.${BASH_REMATCH[1]}"
else
    echo "Expected a final LST-stacked baseline file, got $fn" >&2
    exit 1
fi
export LST_STACK_DIR
LST_STACK_DIR=$(cd "$(dirname "$fn")" && pwd)

# The fit forks workers, so use one BLAS thread per worker.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export SAVE_MODELS=TRUE WRITE_SUBTRACTED_FILES=FALSE
unset NOTEBOOK_SETTINGS

model_dir="${LST_STACK_DIR}/lst_stacked_pulsar_model"
mkdir -p "$model_dir"
export OUT_DIR
OUT_DIR=$(mktemp -d "$model_dir/.fit.XXXXXX")
trap 'rm -rf -- "$OUT_DIR"' EXIT

nb_outdir="$nb_output_repo/lst_stacked_pulsar_subtraction"
mkdir -p "$nb_outdir"
nb_outfile="$(basename "$LST_STACK_DIR").lst_stacked_pulsar_subtraction.html"
jupyter nbconvert --to html --execute --ExecutePreprocessor.timeout=-1 \
    --output-dir "$OUT_DIR" --output "$nb_outfile" \
    "$nb_template_dir/lst_stacked_pulsar_subtraction.ipynb"

model_file=lst_stacked_pulsar_models.npz
if [[ ! -s "$OUT_DIR/$model_file" ]]; then
    echo "The pulsar model notebook did not produce $model_file" >&2
    exit 1
fi

mv "$OUT_DIR/$nb_outfile" "$nb_outdir/$nb_outfile"
mv "$OUT_DIR/$model_file" "$model_dir/$model_file"
echo "Wrote the LST-stack pulsar model to $model_dir/$model_file"
