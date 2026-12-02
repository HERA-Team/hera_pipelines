#!/bin/bash

set -euo pipefail

task="$1"
run_dir="$2"
cd "$run_dir"

export SIGNAL_LOSS_TASK="$task"
export SIGNAL_LOSS_MANIFEST="$run_dir/manifest.json"
export TMPDIR
TMPDIR="$(mktemp -d "$run_dir/tmp/task-${task}.XXXXXX")"
trap 'rm -rf -- "$TMPDIR"' EXIT
export JUPYTER_PATH="$run_dir/jupyter"
export JUPYTER_CONFIG_DIR="$TMPDIR/jupyter-config"
export JUPYTER_RUNTIME_DIR="$TMPDIR/jupyter-runtime"
export IPYTHONDIR="$TMPDIR/ipython"
export MPLCONFIGDIR="$TMPDIR/matplotlib"
export XDG_CACHE_HOME="$TMPDIR/cache"
export NUMBA_CACHE_DIR="$run_dir/tmp/numba"
export PYTHONDONTWRITEBYTECODE=1
export HDF5_USE_FILE_LOCKING=FALSE
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1

python -m nbconvert --to notebook --execute \
    --ExecutePreprocessor.kernel_name=idr3-signal-loss \
    --ExecutePreprocessor.timeout=-1 \
    --output "${task}.ipynb" --output-dir "$run_dir/notebooks" \
    "$run_dir/h6c_idr3_calibrate_nonredundant.ipynb"
