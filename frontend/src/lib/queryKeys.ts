// Shared React Query keys.

/** The chat history list (`GET /chat/sessions`). */
export const SESSIONS_KEY = ["chat-sessions"] as const;

/** What a question searches (`GET /documents/searchable`). Under ["documents"], so whatever
 * refreshes the document lists refreshes these counts too. */
export const SEARCHABLE_KEY = ["documents", "searchable"] as const;

/** Classes, subjects and chapters to pick from (`GET /documents/topics`); refreshed like the above. */
export const TOPICS_KEY = ["documents", "topics"] as const;
