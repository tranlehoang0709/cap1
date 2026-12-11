"""Read both trees; write audit artifacts only under the official cap1 root."""
import ast,collections,difflib,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OLD=ROOT/'.worktrees/tichhopv7-integration'
OUT=Path(__file__).parent
def git(cwd,*args):return subprocess.check_output(['git','-C',str(cwd),*args])
def paths(cwd):return set(git(cwd,'ls-files','-z').decode().split('\0'))-{''}
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1048576),b''):h.update(data)
    return h.hexdigest()
def is_source(p):
    return not any(part in ('.codex','logs','artifacts','dist','node_modules','__pycache__','.next','.pytest_cache')
                   or part.startswith('build') for part in Path(p).parts)
inventory=[];patch=[];counts=collections.Counter();functions=[]
tracked=paths(ROOT)|paths(OLD)
tracked.add('AI_SERVER/tests/test_planning_official_20261210.py')
for relative in sorted(tracked):
    if not is_source(relative):
        counts['EXCLUDED_GENERATED_EVIDENCE_OR_DEPENDENCY']+=1
        continue
    a,b=ROOT/relative,OLD/relative
    if a.is_dir() or b.is_dir():continue
    row={'file':relative,'source':is_source(relative),'official_sha256':sha(a) if a.exists() else None,
         'v7_worktree_sha256':sha(b) if b.exists() else None}
    if row['official_sha256']==row['v7_worktree_sha256']:row['status']='IDENTICAL'
    elif not a.exists():row['status']='ONLY_V7'
    elif not b.exists():row['status']='ONLY_OFFICIAL'
    else:
        left,right=a.read_bytes(),b.read_bytes()
        row['status']='LINE_ENDINGS_ONLY' if left.replace(b'\r\n',b'\n')==right.replace(b'\r\n',b'\n') else 'CONTENT_DIFFERS'
    counts[row['status']]+=1
    if row['source'] and row['status'] not in ('IDENTICAL','LINE_ENDINGS_ONLY'):
        if a.exists() and b.exists():
            result=subprocess.run(['git','diff','--no-index','--numstat','--',str(b),str(a)],capture_output=True,text=True,encoding='utf-8')
            row['git_numstat']=result.stdout.strip();row['git_exit']=result.returncode
            # Full text diff excludes secrets/configuration and build/evidence output.
            result=subprocess.run(['git','diff','--no-index','--no-ext-diff','--',str(b),str(a)],capture_output=True,text=True,encoding='utf-8',errors='replace')
            patch.append(result.stdout)
        if relative=='AI_SERVER/app/services/live_local.py':
            left=a.read_text(encoding='utf-8-sig');right=b.read_text(encoding='utf-8-sig')
            row['official_lines']=len(left.splitlines());row['v7_lines']=len(right.splitlines())
            def funcs(text):return {n.name:ast.get_source_segment(text,n) for n in ast.walk(ast.parse(text)) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
            current,previous=funcs(left),funcs(right)
            for name in sorted(current.keys()|previous.keys()):
                if current.get(name)!=previous.get(name):functions.append({'function':name,'status':'OFFICIAL_ONLY' if name not in previous else 'V7_ONLY' if name not in current else 'DIFFERENT'})
    inventory.append(row)
summary={'official_root':str(ROOT),'official_branch':git(ROOT,'branch','--show-current').decode().strip(),
    'official_head':git(ROOT,'rev-parse','HEAD').decode().strip(),'v7_head':git(OLD,'rev-parse','HEAD').decode().strip(),
    'tracked_union':len(tracked),'source_files_compared':len(inventory),'all_tracked_counts':dict(counts),
    'source_counts':dict(collections.Counter(r['status'] for r in inventory if r['source'])),
    'live_local_changed_functions':functions,'source_differences':[r for r in inventory if r['source'] and r['status'] not in ('IDENTICAL','LINE_ENDINGS_ONLY')]}
(OUT/'sha256-inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'source-comparison.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'source-diff-v7-to-official.patch').write_text(''.join(patch),encoding='utf-8')
print(json.dumps({k:v for k,v in summary.items() if k not in ('source_differences','live_local_changed_functions')},ensure_ascii=False))
print(json.dumps(functions,ensure_ascii=False))
