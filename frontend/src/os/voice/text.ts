// jarvis-os: turn a chat reply into speakable sentences.

/** Remove markdown and other things that read badly out loud. */
export function toSpeakable(markdown: string): string {
  return (
    markdown
      // Fenced code is not read aloud.
      .replace(/```[\s\S]*?(```|$)/g, ' ')
      .replace(/`([^`]*)`/g, '$1')
      // Images, then links (keep the link text).
      .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
      .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
      .replace(/https?:\/\/\S+/g, ' ')
      // Headings, quotes, list markers, table pipes, rules.
      .replace(/^\s{0,3}#{1,6}\s+/gm, '')
      .replace(/^\s*>\s?/gm, '')
      .replace(/^\s*([-*+]|\d+[.)])\s+/gm, '')
      .replace(/^\s*\|?\s*:?-{3,}.*$/gm, ' ')
      .replace(/\|/g, ', ')
      .replace(/^\s*([-*_]\s*){3,}$/gm, ' ')
      // Emphasis.
      .replace(/(\*\*|__)(.*?)\1/g, '$2')
      .replace(/(\*|_)(\S(?:.*?\S)?)\1/g, '$2')
      .replace(/~~(.*?)~~/g, '$1')
      // Emoji and pictographs.
      .replace(/[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu, '')
      .replace(/[ \t]+/g, ' ')
      .replace(/\s*\n+\s*/g, '\n')
      .trim()
  );
}

const MAX_CHUNK = 260;
// Short sentences ("Certainly.") are joined to the next one.
const MIN_CHUNK = 40;

/**
 * Split off the complete sentences at the start of `text`.
 *
 * Returns the sentences and `used`, how many characters of `text` they took;
 * the rest is an unfinished sentence to try again with more text. With
 * `final`, everything is returned. With `first`, the first sentence comes out
 * on its own, however short, so the voice starts quickly.
 */
export function takeSentences(
  text: string,
  final = false,
  first = false,
): { done: string[]; used: number } {
  const done: string[] = [];
  const re = /([.!?…]+["')\]]*|\n)(\s+|$)/g;
  let start = 0; // start of the sentence being read
  let used = 0; // end of the last chunk handed out
  let chunk = '';
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    // While text is still streaming, a full stop at the very end may not end
    // a sentence: "3." can continue as "3.5".
    if (!final && m.index + m[0].length >= text.length && m[2] === '') break;
    const sentence = text.slice(start, m.index + m[1].length).trim();
    start = m.index + m[0].length;
    if (!sentence) continue;
    chunk = chunk ? `${chunk} ${sentence}` : sentence;
    const limit = first && done.length === 0 ? 1 : MIN_CHUNK;
    if (chunk.length >= limit || m[1] === '\n') {
      done.push(chunk);
      chunk = '';
      used = start;
    }
  }
  if (final) {
    const tail = `${chunk} ${text.slice(start)}`.trim();
    if (tail) done.push(tail);
    used = text.length;
  } else if (text.length - used > MAX_CHUNK * 1.5) {
    // A very long run-on sentence: cut at a comma or space so nothing waits.
    const cut = Math.max(text.lastIndexOf(', ', used + MAX_CHUNK), text.lastIndexOf(' ', used + MAX_CHUNK));
    if (cut > used) {
      done.push(text.slice(used, cut + 1).trim());
      used = cut + 1;
    }
  }
  return { done: done.filter((s) => /[\p{L}\p{N}]/u.test(s)), used };
}
