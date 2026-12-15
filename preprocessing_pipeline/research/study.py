"""Track supporting inputs in addition to directly executed stage modules."""
from . import core
from .core import DAG, M, RAW, REF, G, Path, sha, load, save, plan
import pandas as pd

def run(root,config,stage='all',resume=True,dry=False):
    import os
    os.chdir(root)
    DAG['synthesis']=('synthesis',['figures'])
    if dry:
        return plan(stage)
    support=M/'SUPPORT_HASHES.json'
    marker=M/'RUN.json'
    module=Path(__file__).parent
    dependencies={
        'audit':[G,REF/'analysis_grid_250m.tif',REF/'kerala_land_mask_250m.tif',REF/'kerala_boundary.gpkg',
                 M.parent/'MASTER_FILE_INVENTORY.csv',M.parent/'LOGICAL_DATASET_REGISTRY.csv',
                 M.parent/'DATASET_PROVENANCE.csv',M.parent/'phase_ii/OUTPUT_CHECKSUMS.sha256'],
        'hydrology':[module/'drainage.py'],'soil':[module/'soil.ps1'],
        'qa':list(Path('tests').rglob('test*.py')),
        'synthesis':[module/'synthesis.py',module/'shoreline.py',module/'supplement.py',module/'lineage.py',
                     Path('config/shoreline_evidence.json'),M.parent/'RESEARCH_DOCUMENT_INPUTS.csv',
]}
    hashes={k:{p.resolve().relative_to(Path.cwd()).as_posix():sha(p) for p in paths} for k,paths in dependencies.items()}
    if resume and marker.exists():
        state=load(marker)
        if support.exists():
            previous=load(support)
            changed={k for k in dependencies if hashes[k]!=previous.get(k)}
            for step in list(state['stages']):
                if changed.intersection(plan(step)):
                    state['stages'][step]['status']='invalidated'
            if changed:
                save(marker,state)
        # Recheck raw bytes on a resumed full run, even if stage output hashes still match.
        if stage in ('all','research'):
            core.check_raw()
            if (M/'historical.json').exists():
                for p,h in load(M/'historical.json').items():
                    if sha(p)!=h:
                        raise ValueError(f'Prior output changed {p}')
    save(support,hashes)
    return core.run(root,config,stage,resume,dry)
