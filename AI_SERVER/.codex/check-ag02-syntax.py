import json,re,subprocess,hashlib
from pathlib import Path
root=Path(r'E:/learn/AI_Project/cap1');build=root/'xiaozhi-esp32/build-ag02-20261202';entries=json.loads((build/'compile_commands.json').read_text());targets=['audio_codec.cc','no_audio_codec.cc','afe_audio_engine.cc','custom_wake_word.cc'];result=[]
def body(text):
 s=text.index('bool AudioCodec::InputData(');s=text.index('{',s);depth=0
 for i in range(s,len(text)):
  depth+=(text[i]=='{')-(text[i]=='}')
  if depth==0:return text[s:i+1]
old=body((root/'AI_SERVER/.codex/ag02-refactor-before/audio_codec.cc').read_text(encoding='utf-8'));new=body((root/'xiaozhi-esp32/main/audio/audio_codec.cc').read_text(encoding='utf-8'))
head='#include <vector>\n#include <cstdint>\n#include <cstddef>\n'
classes=''
for name,code in [('Old',old),('New',new)]:
 classes+=f'''struct {name} {{ int returned; int calls=0;
 constexpr int Read(int16_t* p, int n) {{ ++calls; for(int i=0;i<n && i<returned;++i)p[i]=7;return returned; }}
 constexpr bool InputData(std::vector<int16_t>& data) {code}
 }};\n'''
tests='''constexpr bool checks(){
 {Old c{80};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=160||v[80]!=0)return false;}
 {New c{80};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=80||v.back()!=7)return false;}
 {New c{160};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=160)return false;}
 for(int n:{0,-1,161}){New c{n};std::vector<int16_t> v(160);if(c.InputData(v)||!v.empty())return false;}
 {New c{1};std::vector<int16_t> v;if(c.InputData(v)||c.calls)return false;}
 return true;
}
static_assert(checks(),"InputData partial/full/error contract failed");
'''
test=root/'AI_SERVER/.codex/ag02-input-contract.cc';test.write_text(head+classes+tests,encoding='utf-8')
image=build/'xiaozhi.bin';before=hashlib.sha256(image.read_bytes()).hexdigest()
for entry in entries:
 file=entry['file'].replace('\\','/')
 if file.rsplit('/',1)[-1] not in targets:continue
 command=entry['command'];command=re.sub(r'\s-o\s+(?:"[^"]*"|\S+)','',command);command=re.sub(r'\s-(?:MD|MMD)\b','',command);command=re.sub(r'\s-(?:MF|MT|MQ)\s+(?:"[^"]*"|\S+)','',command);command=command.replace(' -c ',' -fsyntax-only ')
 p=subprocess.run(command,cwd=entry['directory'],capture_output=True,text=True);result.append(dict(file=file,exit_code=p.returncode,output=p.stdout+p.stderr));assert p.returncode==0,result[-1]
 if file.endswith('/audio_codec.cc'):
  tc=command.replace(entry['file'],str(test))+' -std=c++23';p=subprocess.run(tc,cwd=entry['directory'],capture_output=True,text=True);result.append(dict(file=str(test),exit_code=p.returncode,output=p.stdout+p.stderr));assert p.returncode==0,result[-1]
assert hashlib.sha256(image.read_bytes()).hexdigest()==before
(root/'AI_SERVER/.codex/ag02-syntax-evidence.json').write_text(json.dumps(dict(checks=result,image_unchanged_sha256=before,no_object_or_firmware_build=True),indent=2),encoding='utf-8');print(json.dumps(result))
