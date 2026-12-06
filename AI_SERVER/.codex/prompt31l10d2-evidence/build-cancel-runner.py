from pathlib import Path
directory=Path(__file__).parent
source=(directory/'runtime-resume.py').read_text(encoding='utf-8')
source=source.replace("OUT/'native-crud-resume.json'", "OUT/'native-cancel.json'")
start=source.index('   before=await read(title);')
end=source.index("   await native('cancel',",start)
source=source[:start]+source[end:]
(directory/'runtime-cancel.py').write_text(source,encoding='utf-8')
