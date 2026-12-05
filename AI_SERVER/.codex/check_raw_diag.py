import sys,importlib.util,struct,zlib,tempfile,json,ast
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
def load(name,p):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
capture=load('capture',root/'scripts/capture_uart.py');analysis=load('analysis',root/'scripts/analyze_raw_i2s.py')
values=[(-1 if i%2 else 1)*(65536 if i<1600 else 5000*65536) for i in range(3200)];data=struct.pack('<3200i',*values);crc=zlib.crc32(data)
header=f'AIVA_RAW1 BEGIN samples=3200 frames=2 dropped=0 max_hook_us=3 crc32={crc:08x}\n'
frames=['AIVA_RAW1 FRAME 0 0 1600 16000 1000000 12 0\n','AIVA_RAW1 FRAME 1600 1600 1600 16000 1100000 12 1\n']
chunks=[f'AIVA_RAW1 DATA {i} {data[i:i+128].hex()}\n' for i in range(0,len(data),128)];end=f'AIVA_RAW1 END crc32={crc:08x}\n'
class Port:
 def __init__(self,lines):self.lines=iter(lines);self.writes=[]
 def write(self,b):self.writes.append(b)
 def readline(self):return next(self.lines).encode()
checks=[]
for name,lines,valid in [('valid',[header]+frames+chunks+[end],True),('crc',[header]+frames+chunks+[end.replace(f'{crc:08x}','00000000')],False),('gap',[header]+frames+chunks[1:]+[end],False),('dropped',[header.replace('dropped=0','dropped=1')]+frames+chunks+[end],False),('frame_gap',[header,frames[0],frames[1].replace('1600 1600','1601 1600')]+chunks+[end],False)]:
 with tempfile.TemporaryDirectory(dir=root/'.codex',prefix='raw-diag-check-') as d:
  port=Port(lines)
  try:capture.collect_raw(port,Path(d),True);passed=valid
  except ValueError:passed=not valid
  assert passed,name
  assert port.writes==[b'raw dump\n']
  if valid:
   raw=next(Path(d).glob('*.bin'));meta=next(Path(d).glob('*.json'));v,m=analysis.load_capture(raw,meta);r=analysis.compare(v,{'noise':[0,.1],'speech':[.1,.2]})
   assert [x['shift'] for x in r]==[12,13,14,15,16]
   assert r[0]['speech']['saturation_samples']==1600 and r[-1]['speech']['saturation_samples']==0
   assert r[-1]['noise']['rms']==1 and r[-1]['speech']['rms']==5000
   assert 73<r[-1]['estimated_snr_db']<75
   checks.append('five-scale arithmetic/SNR synthetic fixture')
  checks.append(name)
for p in [root/'scripts/capture_uart.py',root/'scripts/analyze_raw_i2s.py']:ast.parse(p.read_text(encoding='utf-8'))
result={'checks':checks,'status':'PASS','scope':'offline synthetic protocol/arithmetic only; no COM, network, inference or microphone measurement'};(root/'.codex/raw-diag-checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
