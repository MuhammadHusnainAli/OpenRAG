/** The same words in the admin portal and in the agent builder. */
export const GUARDRAILS = [
  ["block_prompt_attacks", "Refuse questions that try to override the rules", "Such as “ignore your instructions”."],
  ["check_answers", "Check answers against their sources", "A second, short AI call per answer. Readers see a note when the passages don't back it."],
  ["grounded_only", "Only show answers the documents back", "The answer appears after it has been checked, not word by word. One without support is replaced by a refusal."],
  ["mask_personal_data", "Hide personal data from the AI", "Replaces email addresses, phone, card and ID numbers in passages with placeholders. Answers can't contain them either."],
  ["screen_harm", "Refuse harmful requests", "A short AI call before every question looks for violence, serious crime, self-harm and harassment."],
] as const;
