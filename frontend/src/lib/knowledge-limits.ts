export const MAX_KNOWLEDGE_FILE_BYTES = 3 * 1024 * 1024;
// Allow JSON escaping and metadata without increasing other API limits.
export const MAX_KNOWLEDGE_UPLOAD_BODY_BYTES = 6 * MAX_KNOWLEDGE_FILE_BYTES + 128 * 1024;
