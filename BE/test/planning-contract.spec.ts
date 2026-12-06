import { ValidationPipe } from '@nestjs/common';
import { ToolSavedPlanPrepareDto } from '../src/modules/calendar/tool-execution.dto';

it('accepts actual JSON session objects with production implicit conversion and rejects unknown write fields',async()=>{
 const pipe=new ValidationPipe({whitelist:true,forbidNonWhitelisted:true,transform:true,
  transformOptions:{enableImplicitConversion:true}});
 const payload={reference:'Fixture',total_sessions:2,source_version:'a'.repeat(64),
  additional_sessions:[{title:'Extra',starts_at:'2099-01-02T18:00:00+07:00',ends_at:'2099-01-02T19:00:00+07:00'}],remove_session_ids:[]};
 const meta={type:'body',metatype:ToolSavedPlanPrepareDto} as const;
 await expect(pipe.transform(payload,meta)).resolves.toMatchObject(payload);
 await expect(pipe.transform({...payload,additional_sessions:[{...payload.additional_sessions[0],user_id:'other'}]},meta))
  .rejects.toThrow();
});
