#!/usr/bin/env bash
# Run from the IDR3_2 analysis directory with h6c_idr3_2 active.
# Prepare only. The operator starts Makeflow separately on herapost-master.
set -euo pipefail

base=$(pwd -P)
here=$(cd "$(dirname "$0")" && pwd -P)
stack="$base/lststack-outputs-131-nights/single_bl_reinpaint_1000ns"
output_root="$base/tilt-corrected-131-nights"
corrected="$output_root/single_bl_reinpaint_1000ns"
root="$base/makeflow-lststack-tilt"
opm="$base/src/hera_opm/scripts"
pipeline="hera_pipelines/pipelines/h6c/idr3/v2/lststack-tilt-correction"
nb="hera_notebook_templates/notebooks/lststack_tilt_correction.ipynb"
index="hera_pipelines/pipelines/h6c/idr3/v2/analysis/task_scripts/build_notebook_index.py"
src="$root/src"

for tool in build_makeflow_from_config.py makeflow_nrao.sh; do
    [[ -x "$opm/$tool" ]] || { echo "Missing $opm/$tool. Run from IDR3_2." >&2; exit 1; }
done

case "${1:-prepare}" in
    prepare)
        # Snapshot just the notebook, task scripts and index builder. Workers need no
        # access to a developer's checkout and later git pulls cannot change this fit.
        origin=$(cd "$here/../../../../../.." && pwd -P)
        [[ -d "$stack" && ! -e "$output_root" && ! -L "$output_root" ]] || {
            echo "Expected $stack and a fresh output tree $output_root" >&2; exit 1;
        }
        for f in "$origin/$nb" "$origin/$index" "$here/prepare.py" "$here/lststack_tilt_correction.toml"; do
            [[ -r "$f" ]] || { echo "Missing $f" >&2; exit 1; }
        done
        mkdir "$root"
        mkdir -p "$src/$pipeline/task_scripts" "$src/$(dirname "$nb")" "$src/$(dirname "$index")"
        cp "$origin/$nb" "$src/$nb"
        cp "$origin/$index" "$src/$index"
        cp "$here"/{prepare.py,prepare_idr3_2.sh,lststack_tilt_correction.toml,README.md} "$src/$pipeline/"
        cp "$here"/task_scripts/{*.py,*.sh} "$src/$pipeline/task_scripts/"
        cp "$here"/{status.sh,report.sh} "$root/"
        cp "$here/prepare_idr3_2.sh" "$root/"
        work="$root/run"
        args=(--output-dir "$corrected" "$stack")
        ;;
    verify)
        "$root/status.sh"
        work="$root/residual"
        args=(--measure-only "$corrected")
        ;;
    *)
        echo "Usage: $0 [prepare|verify]" >&2; exit 2
        ;;
esac

python "$src/$pipeline/prepare.py" --builder "$opm/build_makeflow_from_config.py" \
    --notebook-dir "$src/$(dirname "$nb")" --work-dir "$work" "${args[@]}"
cp "$opm/makeflow_nrao.sh" "$work/"
cd "$work"
if command -v makeflow_analyze >/dev/null; then
    makeflow_analyze -k lststack_tilt_correction.mf
fi
echo "cd $work && ./makeflow_nrao.sh lststack_tilt_correction.mf 12"
