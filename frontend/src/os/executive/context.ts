// jarvis-os: which department card the Command page shows, from what was
// just discussed: the last tool Alfred used, else words in the last request.
export type Department = 'store' | 'markets' | 'executive' | 'memory';

interface Said {
  role: string;
  content: string;
  toolCalls?: { tool: string }[];
}

const BY_TOOL: [string, Department][] = [
  ['store_', 'store'],
  ['approvals_', 'store'],
  ['markets_', 'markets'],
  ['memory_', 'memory'],
  ['executive_', 'executive'],
  ['goals_', 'executive'],
];

const BY_WORDS: [RegExp, Department][] = [
  [/\b(store|shop|orders?|ship(ping|ped)?|stock|inventory|products?|sales|refunds?|returns?|discount)\b/i, 'store'],
  [/\b(crypto|bitcoin|btc|eth|ethereum|stocks?|shares?|watchlist|market|ticker|price alert)\b/i, 'markets'],
  [/\b(remember|memory|forget|you know about)\b/i, 'memory'],
  [/\b(today|plan|goals?|priorit(y|ies)|briefing|schedule|calendar|to-?do|what should i do|what'?s next)\b/i, 'executive'],
];

export function contextFor(messages: Said[]): Department | null {
  for (let i = messages.length - 1; i >= 0 && i >= messages.length - 4; i--) {
    const calls = messages[i].toolCalls ?? [];
    for (let j = calls.length - 1; j >= 0; j--) {
      const hit = BY_TOOL.find(([prefix]) => calls[j].tool.startsWith(prefix));
      if (hit) return hit[1];
    }
  }
  const lastUser = [...messages].reverse().find((m) => m.role === 'user');
  if (!lastUser) return null;
  const hit = BY_WORDS.find(([re]) => re.test(lastUser.content));
  return hit ? hit[1] : null;
}
