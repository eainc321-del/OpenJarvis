/** jarvis-os: the best Claude model on offer, if any (Opus, then Sonnet). */
export function preferredClaude(ids: string[]): string {
  const claude = ids.filter((id) => /^(anthropic\/)?claude-/.test(id));
  const pick = (family: string) =>
    claude.filter((id) => id.includes(`-${family}-`)).sort().reverse()[0];
  return pick('opus') || pick('sonnet') || claude.sort().reverse()[0] || '';
}
