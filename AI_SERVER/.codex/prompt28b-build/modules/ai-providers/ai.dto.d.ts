export type Scope = 'USER' | 'SYSTEM';
export interface Owner {
    scope: Scope;
    userId: string | null;
}
export declare const profileFields: readonly ["assistantName", "systemPrompt", "preferredProviderId", "preferredLlmModelId", "languageCode", "voiceCode"];
export interface Profile {
    assistantName: string | null;
    systemPrompt: string | null;
    preferredProviderId: string | null;
    preferredLlmModelId: string | null;
    languageCode: string | null;
    voiceCode: string | null;
}
export declare const emptyProfile: Profile;
export declare function objectInput(body: unknown, fields: readonly string[], required?: boolean): Record<string, unknown>;
export declare function id(value: unknown): string;
export declare function text(value: unknown, max: number, nullable?: boolean, multiline?: boolean): string | null;
export declare function secretInput(value: unknown): string;
export declare function profileInput(body: unknown): Partial<Profile> & {
    credentialScope?: Scope;
};
