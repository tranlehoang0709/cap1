/** Explicit operator-approved exception. Never enabled by a request or device claim. */
export function localAdminOwner(userId:string, deviceId:string, env:NodeJS.ProcessEnv=process.env):boolean {
  return env.NODE_ENV==='development' && ['localhost','127.0.0.1','::1'].includes(env.DB_HOST??'')
    && env.DB_NAME==='aiva_iot' && /^[1-9]\d*$/.test(deviceId)
    && userId===env.LOCAL_N16R8_ADMIN_OWNER_ID && deviceId===env.LOCAL_N16R8_DEVICE_ID;
}
