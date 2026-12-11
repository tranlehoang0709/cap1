import difflib,hashlib,json,shutil
from pathlib import Path
from elftools.elf.elffile import ELFFile
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
records=[];patch=[]
files=['xiaozhi-esp32/main/application.cc','xiaozhi-esp32/main/application.h',
 'xiaozhi-esp32/main/audio/audio_service.cc','xiaozhi-esp32/main/audio/audio_service.h',
 'xiaozhi-esp32/main/audio/audio_debugger.cc','xiaozhi-esp32/main/audio/audio_debugger.h',
 'xiaozhi-esp32/scripts/audio_debug_server.py','AI_SERVER/app/services/robot_transport.py',
 'AI_SERVER/app/services/live_local.py']
for relative in files:
    before=HERE/'before'/relative
    if relative.endswith('application.h'):before=HERE/'before/application.h'
    old=before.read_text(encoding='utf-8').splitlines(keepends=True)
    new=(ROOT/relative).read_text(encoding='utf-8').splitlines(keepends=True)
    delta=list(difflib.unified_diff(old,new,fromfile='before/'+relative,tofile='after/'+relative));patch.extend(delta)
    records.append({'file':relative,'added':sum(s.startswith('+') and not s.startswith('+++') for s in delta),
        'deleted':sum(s.startswith('-') and not s.startswith('---') for s in delta),
        'sha256':hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()})
(HERE/'source.diff').write_text(''.join(patch),encoding='utf-8')
(HERE/'changes.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
for suffix in ('bin','elf'):shutil.copyfile(ROOT/f'xiaozhi-esp32/build/xiaozhi.{suffix}',HERE/f'xiaozhi-31l33.{suffix}')
images=[]
for name in ('xiaozhi-31l33.bin','xiaozhi-31l33-capture.bin'):
    path=HERE/name
    images.append({'file':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,
        'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'flashed':False})
assets=hashlib.sha256((ROOT/'xiaozhi-esp32/build/generated_assets.bin').read_bytes()).hexdigest()
assert assets=='f20e69ea026c3fc2acfacf2c0329f40c7ec39ad54ab9d7e2e2a135d739c6729b'
(HERE/'build-artifacts.json').write_text(json.dumps({'normal':images[0],'capture':images[1],
    'assets_sha256':assets,'assets_write_needed':False},indent=2),encoding='utf-8')
comparison=[]
for name in ('audio/codecs/no_audio_codec.cc.obj','audio/audio_codec.cc.obj'):
    old=ROOT/'xiaozhi-esp32/build-ag02-functional-20261203/esp-idf/main/CMakeFiles/__idf_main.dir'/name
    new=ROOT/'xiaozhi-esp32/build/esp-idf/main/CMakeFiles/__idf_main.dir'/name
    with old.open('rb') as a,new.open('rb') as b:
        x,y=ELFFile(a),ELFFile(b)
        for section in x.iter_sections():
            if section.name.startswith('.text.') and any(t in section.name for t in ('Write','Read','InputData','OutputData')):
                current=y.get_section_by_name(section.name)
                comparison.append({'object':name,'section':section.name,
                    'old_sha256':hashlib.sha256(section.data()).hexdigest(),
                    'new_sha256':hashlib.sha256(current.data()).hexdigest() if current else None,
                    'identical':bool(current and current.data()==section.data())})
(HERE/'stable-dsp-sections.json').write_text(json.dumps(comparison,indent=2),encoding='utf-8')
print(json.dumps({'images':images,'dsp_sections_compared':len(comparison),
    'dsp_sections_identical':sum(c['identical'] for c in comparison)}))
