import importlib.machinery, pathlib, sys
root=pathlib.Path.cwd()
base=root/'.codex/prompt31l8a-before/AI_SERVER'
original=importlib.machinery.SourceFileLoader.get_code
def load(self, fullname):
 try: relative=pathlib.Path(self.path).resolve().relative_to(root.resolve())
 except ValueError:return original(self,fullname)
 saved=base/relative
 if saved.is_file():return compile(saved.read_bytes(),self.path,'exec')
 return original(self,fullname)
importlib.machinery.SourceFileLoader.get_code=load
import pytest
files=[str(p) for p in pathlib.Path('tests').glob('test_*.py') if p.name.startswith(tuple('test_'+name for name in ['memory','voice_memory','pa_','personalization','calendar','reminder','planning','saved_plan','multi_intent','intent_dialogue','business_alignment','runtime_routing','context_31f','recurring','occurrence','execution_reconciliation','semantic_','shared_semantic'])) and p.name!='test_shared_semantic_31l8a.py']
sys.exit(pytest.main(files+['-q','-p','no:cacheprovider','--assert=plain']))
