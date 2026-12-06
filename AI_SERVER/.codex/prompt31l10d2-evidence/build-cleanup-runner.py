from pathlib import Path
directory=Path(__file__).parent
source=(directory/'runtime-cancel.py').read_text(encoding='utf-8')
source=source.replace("OUT/'native-cancel.json'", "OUT/'fixture16-cleanup.json'")
source=source.replace('FixturePlanningc485ee','FixturePlanningfee4b5').replace("plan_id='15'", "plan_id='16'").replace("str(helper),'15'", "str(helper),'16'")
source=source.replace("'plan_delete_proposal')\n   await confirm", "'plan_delete_proposal',{'target_query':title,'cancel_scope':'remaining','scope_text':'phần còn lại'})\n   await confirm")
source=source.replace('PASS_NATIVE_BACKEND_MYSQL_CORE_CRUD_WITH_CREATE_EVIDENCE','PASS_FIXTURE_CLEANUP_NOT_NATIVE')
(directory/'runtime-cleanup16.py').write_text(source,encoding='utf-8')
