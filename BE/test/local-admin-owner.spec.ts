import { localAdminOwner } from '../src/modules/devices/local-admin-owner';
describe('explicit local N16R8 Admin exception',()=>{
  const env={NODE_ENV:'development',DB_HOST:'127.0.0.1',DB_NAME:'aiva_iot',LOCAL_N16R8_ADMIN_OWNER_ID:'1',LOCAL_N16R8_DEVICE_ID:'7'};
  it('allows only the configured local account and device',()=>{
    expect(localAdminOwner('1','7',env)).toBe(true);
    expect(localAdminOwner('2','7',env)).toBe(false);
    expect(localAdminOwner('1','8',env)).toBe(false);
  });
  it('fails closed without opt-in or outside local development',()=>{
    expect(localAdminOwner('1','7',{})).toBe(false);
    expect(localAdminOwner('1','7',{...env,NODE_ENV:'production'})).toBe(false);
    expect(localAdminOwner('1','7',{...env,DB_HOST:'remote.example'})).toBe(false);
  });
});
