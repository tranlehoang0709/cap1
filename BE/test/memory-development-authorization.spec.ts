import { ConfigService } from '@nestjs/config';
import { DevicesService, isolatedDeviceGrant } from '../src/modules/devices/devices.service';

const scopes = ['memory.create', 'memory.query', 'memory.update', 'memory.delete'];
const expiresAt = new Date(Date.now() + 60 * 60 * 1000).toISOString();

function isolatedConfig(grantScopes = scopes, dbName = 'aiva_iot_test_31i2') {
  return new ConfigService({
    database: { host: '127.0.0.1', port: 43316, name: dbName },
    toolExecution: { isolatedCalendarCreateGrants: JSON.stringify([{
      mode: 'development', userId: '9', deviceId: '6', scopes: grantScopes,
      allowReconnect: true, expiresAt,
    }]) },
    DEVICE_AUTH_CONTRACT_APPROVED: 'true',
    'auth.accessTokenSecret': 'test-secret',
  });
}

describe('isolated PA-04 Memory development authorization', () => {
  it.each(scopes)('accepts the named bounded development scope %s', scope => {
    const config = isolatedConfig();
    expect(isolatedDeviceGrant(config, '9', '6')?.scopes).toEqual(scopes);
    expect(isolatedDeviceGrant(config, '9', '6')?.scopes).toContain(scope);
  });

  it('rejects missing scopes, production databases, duplicate and unknown scopes', () => {
    expect(isolatedDeviceGrant(isolatedConfig(['memory.create', 'memory.query']), '9', '6')?.scopes)
      .toEqual(['memory.create', 'memory.query']);
    expect(isolatedDeviceGrant(isolatedConfig(['memory.create', 'memory.query']), '10', '6')).toBeUndefined();
    expect(isolatedDeviceGrant(isolatedConfig(scopes, 'aiva_iot'), '9', '6')).toBeUndefined();
    expect(isolatedDeviceGrant(isolatedConfig([...scopes, 'memory.*']), '9', '6')).toBeUndefined();
    expect(isolatedDeviceGrant(isolatedConfig(['memory.create', 'memory.create']), '9', '6')).toBeUndefined();
    expect(isolatedDeviceGrant(isolatedConfig(scopes, 'aiva_iot_test_31i2'), '9', '7')).toBeUndefined();
  });

  it('binds the isolated Memory session to owner/device and retires replaced sessions', () => {
    const devices = new DevicesService(null as any, null as any);
    devices.activateToolSession('9', '6', 'bound-session', expiresAt);
    expect(() => devices.assertToolSession('9', '6', 'bound-session', expiresAt)).not.toThrow();
    expect(() => devices.assertToolSession('10', '6', 'bound-session', expiresAt)).toThrow();
    expect(() => devices.assertToolSession('9', '7', 'bound-session', expiresAt)).toThrow();
    devices.activateToolSession('9', '6', 'new-session', expiresAt);
    expect(() => devices.assertToolSession('9', '6', 'bound-session', expiresAt)).toThrow();
    expect(() => devices.assertToolSession('9', '6', 'new-session', expiresAt)).not.toThrow();
  });
});
