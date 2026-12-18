#!/bin/bash
set -eu
cd "$(dirname "$0")"
python - "${1:-run}" "${2:-residual}" <<'PY'
import numpy as np
from pathlib import Path
import sys
def load_fit(path):
    p=Path(path)/'fit/lststack_ee_nn_tilt.npz'
    if not p.is_file(): sys.exit(f'Waiting for {p}')
    with np.load(p) as z:
        return dict(z)
a,b=map(load_fit,sys.argv[1:])
if bool(a['measured_on_corrected_stack']) or not bool(b['measured_on_corrected_stack']):
    sys.exit('Expected original and corrected fits, in that order')
for k in ('lst_bin_h','freqs_win'):
    if not np.array_equal(a[k],b[k]):sys.exit(f'Different grids for {k}')
f=a['freqs_win']/1e6
t=a['lst_bin_h']
ok=np.isfinite(a['d_win']).all(-1)&np.isfinite(b['d_win']).all(-1)
ok &= ((a['status']=='fit')&(b['status']=='fit'))[:,None]
print('RMS |ee - nn shift| in arcmin, before -> after, on common unsmoothed windows')
for label,m in [('All fitted bins',ok),('LST 6-8 h',ok&((t>=6)&(t<8))[:,None])]:
    for name,mask in [('full band',m),('156-158 MHz',m&(abs(f-157)<1)),('170-174 MHz',m&(abs(f-172)<2))]:
        if not mask.any():
            print(label,name,'no matched windows')
            continue
        x,y=(np.sqrt(np.mean(np.sum(z['d_win'][mask]**2,axis=-1))) for z in (a,b))
        print(f'{label:16} {name:13} {x:7.3f} -> {y:7.3f}  ({mask.sum()} windows)')
PY
