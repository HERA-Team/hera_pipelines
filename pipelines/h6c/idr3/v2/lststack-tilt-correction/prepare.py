"""Build the three-stage OPM workflow in a fresh run directory."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess

import toml


HERE = Path(__file__).resolve().parent
FINAL = re.compile(r'zen\.LST\.baseline\.(\d+)_(\d+)\.sum\.uvh5')


def inputs(paths):
    """Accept stack directories or explicit final sum files. Keep the FR0 siblings implicit."""
    files = {}
    for path in paths:
        if path.is_dir():
            candidates = sorted(f for f in path.glob('zen.LST.baseline.*.sum.uvh5') if FINAL.fullmatch(f.name))
            if not candidates:
                raise ValueError(f'No final baseline files in {path}')
        else:
            candidates = [path]
        for f in candidates:
            m = FINAL.fullmatch(f.name)
            if m is None or not f.is_file():
                raise ValueError(f'Expected a final zen.LST.baseline.<a>_<b>.sum.uvh5 file, got {f}')
            pair = tuple(sorted(map(int, m.groups())))
            if pair in files:
                raise ValueError(f'Duplicate baseline in {f} and {files[pair]}')
            files[pair] = f.absolute()
    return sorted(files.values(), key=lambda f: f.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+', type=Path, help='stack directories or individual final sum files')
    parser.add_argument('--work-dir', required=True, type=Path, help='new directory for Makeflow, sums and fit')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output-dir', type=Path, help='new directory for corrected copies')
    mode.add_argument('--measure-only', action='store_true', help='fit the residual on corrected data without writing UVH5')
    parser.add_argument('--notebook-dir', type=Path, help='directory containing lststack_tilt_correction.ipynb')
    parser.add_argument('--conda-env', help='worker environment name or absolute path')
    parser.add_argument('--builder', default='build_makeflow_from_config.py', help='OPM Makeflow builder')
    args = parser.parse_args()
    try:
        files = inputs(args.paths)
    except ValueError as exc:
        parser.error(str(exc))

    cfg = toml.load(HERE / 'lststack_tilt_correction.toml')
    template = cfg['NOTEBOOK_TEMPLATE_OPTS']
    notebook_dir = (args.notebook_dir or Path(template['nb_template_dir'])).resolve()
    nb = notebook_dir / 'lststack_tilt_correction.ipynb'
    if not nb.is_file():
        parser.error(f'Missing {nb}. Set --notebook-dir to the notebook checkout’s notebooks directory.')
    work = args.work_dir.resolve()
    out = args.output_dir.resolve() if args.output_dir else None
    if args.measure_only:
        cfg['WorkFlow']['actions'].remove('APPLY_TILT_CORRECTION')
    destinations = [work, out] if out else [work]
    if out and (work == out or out in work.parents or work in out.parents):
        parser.error('Choose distinct work and output directories outside one another.')
    for path in destinations:
        if path.exists():
            parser.error(f'{path} already exists. Resume the existing Makeflow or choose a fresh directory.')
    # OPM renders commands into shell wrappers without quoting path arguments.
    for path in [*destinations, notebook_dir, HERE, *files]:
        if not re.fullmatch(r'[\w./+\-]+', str(path)):
            parser.error(f'Unsupported shell characters in OPM path {path}')
    builder = shutil.which(args.builder)
    if not builder:
        parser.error(f'Cannot find {args.builder}. Activate the HERA environment or pass --builder.')
    if args.conda_env:
        if not re.fullmatch(r'[\w./+\-]+', args.conda_env):
            parser.error('Unsupported shell characters in --conda-env')
        cfg['Options']['conda_env'] = args.conda_env
    config = work / 'lststack_tilt_correction.toml'
    cfg['Options']['path_to_do_scripts'] = str(HERE / 'task_scripts')
    template['nb_template_dir'] = str(notebook_dir)
    cfg['NOTEBOOK_OPTS'].update(toml_file=str(config), nb_output_repo=str(work / 'reports'))
    cfg['TILT_OPTS'].update(outdir=str(work / 'fit'), corrected_dir=str(out) if out else '')
    siblings = [f.with_suffix('.FR0filt.uvh5') for f in files]
    all_files = files + [p for p in siblings if p.is_file()]
    size = sum(f.stat().st_size for f in all_files)
    print(f'{len(files)} inputs, {len(all_files) - len(files)} FR0filt siblings, {size / 1e12:.3f} TB on disk.')
    work.mkdir(parents=True)
    if out:
        out.mkdir(parents=True)
    with config.open('x') as fp:
        toml.dump(cfg, fp)
    (work / 'inputs.txt').write_text(''.join(f'{f}\n' for f in all_files))
    subprocess.run([os.path.abspath(builder), '-c', str(config), '-d', str(work), *map(str, files)],
                   cwd=work, check=True)
    mf = config.with_suffix('.mf')
    if not mf.is_file():
        raise RuntimeError(f'Expected the builder to write {mf}')
    print(f'Prepared {mf}.')
    if out:
        print(f'Corrected files will go to {out}.')
    print(f'On herapost-master with Makeflow available, run:\ncd {work} && makeflow_nrao.sh {mf.name}')


if __name__ == '__main__':
    main()
