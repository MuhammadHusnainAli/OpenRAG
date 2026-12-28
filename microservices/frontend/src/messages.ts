/** While a live turn is on screen, hide the server's copy of the same turn. */
export function withoutLiveTurn<T extends { role: string; content: string }>(messages: T[], question: string): T[] {
  const at = messages.findLastIndex((m) => m.role === "user");
  return at >= 0 && messages[at]?.content === question ? messages.slice(0, at) : messages;
}
