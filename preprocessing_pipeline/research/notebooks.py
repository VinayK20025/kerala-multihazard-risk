"""Build and execute the eight-phase notebook collection using clean Python kernels."""
from .core import *
import nbformat as nb
from nbclient import NotebookClient
import argparse

def ensure(root,stage,source):
    os.chdir(root)
    file=M/'RUN.json'
    config=Path('config/phase_iii_preprocessing.yaml')
    state=load(file) if file.exists() else {}
    entries=state.get('stages',{})
    known={k:v for step in entries.values() for k,v in step.get('outputs',{}).items()}
    if (state.get('config_hash')!=sha(config) or entries.get(stage,{}).get('status')!='executed'
        or not source.exists() or (source.as_posix() in known and sha(source)!=known[source.as_posix()]['sha256'])):
        from .study import run as run_study
        run_study(root,config.resolve(),stage)
    return load(file)['stages'][stage]

def create(entry,spec):
    stage,source,question,idea,formula,code,measure,limit=spec
    ident=entry['id']
    n=int(ident)
    title=entry['title']
    next_step=f'NB{n+1:02}' if n<36 else 'final release audit'
    doc=nb.v4.new_notebook(metadata={'kernelspec':dict(name='python3',language='python',display_name='Python 3')})
    md=nb.v4.new_markdown_cell
    py=nb.v4.new_code_cell
    intro=f"""# NB{ident} · {title}

**Kerala feature study · version 1**

## 01–03 · Research objective and hypothesis

{question}

{idea}

## 04 · Inputs and dependencies

The stage **{stage}** uses {', '.join(DAG[stage][1]) or 'the original inventory, previous checksums and reference grid'}.
The diagnostic below reads `{source}`. Run the project CLI first for the complete pipeline. The notebook can also build missing dependencies from the local data release.

## 05 · Method

{formula}

The executable stage in `preprocessing_pipeline/research/{DAG[stage][0]}.py` produces the study evidence. The calculation below summarises {measure.lower()} without refitting parameters to historical observations."""
    setup=f"""from pathlib import Path
import sys
root = next(p for p in (Path.cwd(), *Path.cwd().parents) if (p / 'config/phase_iii_preprocessing.yaml').is_file())
sys.path.insert(0, str(root))
from preprocessing_pipeline.research.notebooks import ensure, configuration, save, sha
import pandas as pd
import numpy as np
from IPython.display import display, Image
import matplotlib.pyplot as plt
import io
cfg = configuration(root / 'config/phase_iii_preprocessing.yaml')
stage = {stage!r}
source = Path({source!r})
print('Seed', cfg['seed'], 'Grid', cfg['grid']['crs'])"""
    check="""evidence = ensure(root, stage, source)
assert evidence['status'] == 'executed'
df = pd.read_parquet(source) if source.suffix == '.parquet' else pd.read_csv(source)
assert len(df) and df.columns.is_unique
if 'cell_id' in df:
    assert df.cell_id.is_unique
print(len(df), 'rows and', len(df.columns), 'columns')
display(df.iloc[:3, :8])"""
    analysis=f"""result = {code}
result = result.rename('estimate').astype(float)
assert np.isfinite(result.dropna()).all() and result.notna().any()
print('Observed range', result.min(), result.max())
display(result.to_frame())"""
    figure=f"""fig, ax = plt.subplots(figsize=(8, max(3.2, .28 * len(result))))
result.plot.barh(ax=ax, color='#126978', title={measure!r})
ax.grid(axis='x', alpha=.2)
fig.tight_layout()
buffer = io.BytesIO()
fig.savefig(buffer, format='png', dpi=140)
plt.close(fig)
display(Image(data=buffer.getvalue()))"""
    export=f"""target = Path('results/18_publication/supplementary/NB{ident}')
target.mkdir(parents=True, exist_ok=True)
save(target / 'diagnostic.csv', result.reset_index())
from preprocessing_pipeline.research.core import atomic
with atomic(target / 'diagnostic.png') as temp:
    temp.write_bytes(buffer.getvalue())
save(target / 'evidence.json', dict(stage=stage, signature=evidence['signature'], source=source.as_posix(),
    source_sha256=sha(source), seed=cfg['seed'], rows=len(df), statistic={measure!r}))
assert len(pd.read_csv(target / 'diagnostic.csv')) == len(result)
print('Exported', target, 'with', len(result), 'estimates')"""
    doc.cells=[md(intro),md('## 06–07 · Environment and reproducibility'),py(setup),
        md('## 08–09 · Validate inputs and inspect coverage'),py(check),
        md('## 10–12 · Primary calculation and comparison\n\n'+measure+'. Inspect the range before interpreting differences.'),py(analysis),
        md('## 13 · Results'),py(figure),md('## 14–16 · Sensitivity, interpretation and limitations\n\n'+limit),
        py("print('Largest reported value', result.idxmax(), round(float(result.max()), 5))\nprint('Missing estimates', result.isna().sum())"),
        md('## 17–19 · Validate and export evidence'),py(export),
        md('## 20 · References and dependencies\n\nSee the [source inventory](../../data/metadata/phase_iii/DATASET_PROVENANCE.csv), [methods](../../reports/feature_study/METHODS.md) and [stage graph](../../data/metadata/phase_iii/DAG.json). Continue to '+next_step+'.')]
    for i,cell in enumerate(doc.cells):
        cell.id=f'nb{ident}-{i:02}'
    return doc

def execute(start=1,end=36):
    specs=load('config/notebook_analyses.json')
    catalogue=load('config/research_catalogue.json')['notebooks']
    log=Path('reports/feature_study/notebooks.json')
    records=load(log) if log.exists() else {}
    for entry,spec in zip(catalogue,specs,strict=True):
        ident=entry['id']
        if not start<=int(ident)<=end:
            continue
        file=Path('notebooks')/entry['directory']/entry['file']
        doc=create(entry,spec)
        state=load(M/'RUN.json')['stages'].get(spec[0],{})
        fingerprint=hashlib.sha256((nb.writes(doc)+state.get('signature','')+sha(spec[1])).encode()).hexdigest() if Path(spec[1]).exists() else None
        row=records.get(ident,{})
        if fingerprint and row.get('fingerprint')==fingerprint and file.exists() and sha(file)==row['sha256'] and verify(row['exports']):
            continue
        print(now(),file,flush=True)
        started=time.perf_counter()
        NotebookClient(doc,timeout=3600,kernel_name='python3',resources={'metadata':{'path':str(Path.cwd())}}).execute()
        nb.validate(doc)
        assert all(cell.execution_count for cell in doc.cells if cell.cell_type=='code')
        with atomic(file) as t:
            nb.write(doc,t)
        exports={p.as_posix():dict(sha256=sha(p),bytes=p.stat().st_size)
                 for p in (res(18)/'supplementary'/('NB'+ident)).glob('*') if p.is_file()}
        records[ident]=dict(path=file.as_posix(),sha256=sha(file),fingerprint=fingerprint,exports=exports,
                stage=spec[0],source=spec[1],seconds=time.perf_counter()-started,completed=now())
        save(log,records)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--start',type=int,default=1)
    parser.add_argument('--end',type=int,default=36)
    args=parser.parse_args()
    execute(args.start,args.end)
