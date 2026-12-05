export interface MemoryUpdateInput {
    deviceUid: string;
    credential: string;
    expectedOwner: string;
    memory_id: string;
    expected_memory_type: string;
    expected_content: string;
    new_content: string;
    confirmation_proof: string;
}
export interface MemoryDeleteInput {
    deviceUid: string;
    credential: string;
    expectedOwner: string;
    memory_id: string;
    expected_memory_type: string;
    expected_content: string;
    confirmation_proof: string;
}
export declare function memoryDeleteInput(body: unknown): MemoryDeleteInput;
export declare function memoryUpdateInput(body: unknown): MemoryUpdateInput;
