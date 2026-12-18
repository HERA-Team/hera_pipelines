#!/bin/bash
set -eu
cd "$(dirname "$0")"
python3 - <<'PY'
from pathlib import Path
import sys
import toml
root=Path('run')
expected={Path(s).name for s in (root/'inputs.txt').read_text().splitlines()}
out = Path(toml.load(root/'lststack_tilt_correction.toml')['TILT_OPTS']['corrected_dir'])
outputs={f.name for f in out.glob('zen.*.uvh5') if f.stat().st_size}
n=sum(name.endswith('.sum.uvh5') for name in expected)
ready=True
for stage, total in [('TILT_XSPEC', n), ('TILT_FIT', 1), ('APPLY_TILT_CORRECTION', n)]:
    count=len(list(root.glob('*.'+stage+'.out')))
    print(f'{stage}  {count}/{total}')
    ready &= count==total
print(f'UVH5  {len(outputs & expected)}/{len(expected)}')
for f in sorted(root.glob('*.log.error'))[:5]:
    print('Check log',f)
if not ready or expected!=outputs or not (root/'fit/lststack_ee_nn_tilt.npz').is_file():
    sys.exit(1)
print('All expected files present. Ready for residual fit.')
PY
