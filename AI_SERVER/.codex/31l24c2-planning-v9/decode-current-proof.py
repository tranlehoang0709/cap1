"""Read the approved private NVS snapshot; never print or rewrite device values."""
import hashlib,json,struct
from pathlib import Path
OUT=Path(__file__).parent
metadata=json.loads((OUT/'nvs-read-metadata.json').read_text(encoding='utf-8-sig'))
backup=Path(metadata['backup_file']);blob=backup.read_bytes();base=int(metadata['address'],16)
assert len(blob)==int(metadata['size'],16)
partitions=[]
for offset in range(0,0x1000,32):
    magic,kind,sub,address,size,label,flags=struct.unpack('<HBBII16sI',blob[offset:offset+32])
    if magic!=0x50aa:break
    partitions.append({'type':kind,'subtype':sub,'offset':address,'size':size,'label':label.rstrip(b'\0').decode(),'flags':flags})
nvs=next(p for p in partitions if p['label']=='nvs' and p['type']==1 and p['subtype']==2)
assert nvs['offset']>=base and nvs['offset']+nvs['size']<=base+len(blob),'NVS exceeds approved read range'
raw=blob[nvs['offset']-base:nvs['offset']-base+nvs['size']]
pages=sorted((raw[i:i+4096] for i in range(0,len(raw),4096) if raw[i:i+4]!=b'\xff'*4),key=lambda page:struct.unpack_from('<I',page,4)[0])
names={};values={}
for page in pages:
    bitmap=int.from_bytes(page[32:64],'little')
    i=0
    while i<126:
        if (bitmap>>(i*2))&3!=2:
            i+=1;continue
        entry=page[64+i*32:96+i*32];namespace,kind,span=entry[:3]
        if not 1<=span<=126-i or kind not in (1,2,4,8,0x11,0x12,0x14,0x18,0x21,0x41,0x42,0x48):
            i+=1;continue
        try:key=entry[8:24].split(b'\0')[0].decode('utf-8',errors='strict')
        except UnicodeError:
            i+=1;continue
        if namespace==0 and kind==1:names[entry[24]]=key
        elif kind==0x21:
            size=struct.unpack_from('<H',entry,24)[0]
            assert 0<size<=(span-1)*32 and 96+i*32+size<=4096,'Invalid NVS string span'
            values[(namespace,key)]=page[96+i*32:96+i*32+size].rstrip(b'\0').decode('utf-8',errors='strict')
        i+=span
saved={names.get(ns,str(ns))+'.'+key:value for (ns,key),value in values.items()}
uid,credential=saved.get('device.uid'),saved.get('device.credential')
assert uid and credential and 43<=len(credential)<=128,'No valid-shaped provisioned proof decoded'
private=backup.with_name('planning-v9-proof.json')
private.write_text(json.dumps({'deviceUid':uid,'credential':credential,'source':'approved current-device read-only NVS snapshot','source_sha256':hashlib.sha256(blob).hexdigest()},ensure_ascii=False),encoding='utf-8')
result={'source':'current device COM3 NVS, read-only','private_file':str(private),'uid':uid,'proof_present':True,'partition':nvs,
        'read_sha256':hashlib.sha256(blob).hexdigest(),'flash_or_nvs_written':False,'credential_issued':False}
(OUT/'current-proof-metadata.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
