export interface RuntimeConfiguration {
    app: {
        port: number;
        corsOrigins: string[];
    };
    database: {
        host: string;
        port: number;
        user: string;
        password: string;
        name: string;
        connectionLimit: number;
    };
    auth: {
        accessTokenSecret: string;
        refreshTokenSecret: string;
        accessTokenTtlSeconds: number;
        refreshTokenTtlSeconds: number;
        adminEmail: string;
        adminPassword: string;
        adminDisplayName: string;
        adminSeedEnabled: boolean;
        deviceServiceToken: string;
        deviceAuthContractApproved: boolean;
    };
    crypto: {
        encryptionKey: string;
    };
    toolExecution: {
        serviceToken: string;
        calendarWritesEnabled: boolean;
        voiceMutationSecret: string;
        productionCalendarTest: {
            enabled: boolean;
            userId: string;
            deviceId: string;
            expiresAt: string;
            title: string;
            startsAt: string;
            endsAt: string;
            timezone: string;
        };
    };
    smtp: {
        host: string;
        port: number;
        secure: boolean;
        user: string;
        pass: string;
        from: string;
    };
}
export declare function validateEnvironment(environment: Record<string, unknown>): Record<string, unknown>;
export default function configuration(): RuntimeConfiguration;
