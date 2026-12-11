import asyncio,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT/'.env.local')
from app.core.backend_config import BackendSettings
from app.core.gateway_routing_config import GatewayRoutingSettings
from app.models.backend import DeviceProof
from app.services.device_auth import authorize_device
from app.services.audio_context import AudioContext
OUT=Path(__file__).parent
def context():return AudioContext(deadline=time.monotonic()+30)
async def main():
    metadata=json.loads((OUT/'current-proof-metadata.json').read_text())
    proof=json.loads(Path(metadata['private_file']).read_text())
    settings=BackendSettings();assert settings.url.rstrip('/')=='http://127.0.0.1:3000'
    async with settings.create_client() as client:
        session=await authorize_device(client,DeviceProof(deviceUid=proof['deviceUid'],credential=proof['credential']),context(),expected_device_id='3')
        assert session.key.user_id=='2'
        provider,model=GatewayRoutingSettings().target_for(proof['deviceUid'])
        config=await session.resolve(context(),provider_id=provider,model_id=model)
        result={'authenticated':True,'owner':session.key.user_id,'device':session.key.device_id,'session':session.key.session_id,
            'provider':config.provider.code,'model':config.model.modelCode,'proof_source':'current device NVS / approved read-only',
            'credential_changed':False,'credential_issued':False,'mutation':False}
        result['planning_delegation']=bool(await session.calendar_delegation('planning.commit',context()))
        (OUT/'current-auth.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
asyncio.run(main())
