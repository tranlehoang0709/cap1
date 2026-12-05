from pathlib import Path
import hashlib,json,struct,zlib
backup=Path(r'C:/Users/troc/AIVA-backups/ag02-20261202'); fw=Path(r'E:/learn/AI_Project/cap1/xiaozhi-esp32'); data=(backup/'flash-current-16mb.bin').read_bytes();assert len(data)==16777216
parts=[]
for pos in range(0x8000,0x8c00,32):
 magic,typ,sub,offset,size,label,flags=struct.unpack('<HBBII16sI',data[pos:pos+32])
 if magic!=0x50aa:break
 parts.append(dict(type=typ,subtype=sub,offset=offset,size=size,label=label.rstrip(b'\0').decode(),flags=flags))
ota=next(p for p in parts if p['type']==1 and p['subtype']==0);entries=[]
for i in range(2):
 block=data[ota['offset']+i*4096:ota['offset']+i*4096+32];seq=struct.unpack_from('<I',block)[0];state,crc=struct.unpack_from('<II',block,24);entries.append(dict(copy=i,seq=seq,state=state,crc_valid=crc==zlib.crc32(block[:4],0xffffffff)))
valid=[e for e in entries if e['seq']!=0xffffffff and e['state'] not in [3,4] and e['crc_valid']];assert valid,'No valid OTA metadata; manual boot selection review required'
active=max(valid,key=lambda e:e['seq']);apps=[p for p in parts if p['type']==0 and 16<=p['subtype']<32];slot=(active['seq']-1)%len(apps);app=next(p for p in apps if p['subtype']==16+slot)
expected=(fw/'build-prompt17e-20261202-120017/xiaozhi.bin').read_bytes();image=data[app['offset']:app['offset']+len(expected)];matches=image==expected
assert matches,'Actual selected application differs from verified 17E image; preserve full backup and stop rollback assumptions'
outputs={'application-current.bin':image,'partition-table-current.bin':data[0x8000:0x8c00],'otadata-current.bin':data[ota['offset']:ota['offset']+ota['size']],'bootloader-current.bin':data[:16752]};rows=[]
for name,content in outputs.items():
 p=backup/name;assert not p.exists();p.write_bytes(content);assert p.read_bytes()==content;rows.append(dict(file=name,size=len(content),sha256=hashlib.sha256(content).hexdigest()))
rows.insert(0,dict(file='flash-current-16mb.bin',size=len(data),sha256=hashlib.sha256(data).hexdigest()))
result=dict(files=rows,partitions=parts,ota_metadata=entries,selected_slot=app['label'],selected_offset=hex(app['offset']),matches_17e=matches,security=dict(secure_boot=False,flash_encryption=False),partition_matches_17e=outputs['partition-table-current.bin']==(fw/'build-prompt17e-20261202-120017/partition_table/partition-table.bin').read_bytes())
(backup/'device-backup-manifest.json').write_text(json.dumps(result,indent=2),encoding='utf-8');Path(r'E:/learn/AI_Project/cap1/AI_SERVER/.codex/ag02-device-backup-evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
