// jarvis-os: the small hooks the upstream chat input exposes to the OS.
import { useProfile } from '../personal/profile';

type Sender = (text: string) => void;
let sender: Sender | null = null;
let spoken = false;

/** InputArea registers its send function so a voice turn goes through it. */
export function registerChatSender(fn: Sender): () => void {
  sender = fn;
  return () => {
    if (sender === fn) sender = null;
  };
}

/** Send `text` as if typed. False when no chat is on screen. */
export function sendChat(text: string): boolean {
  if (!sender) return false;
  sender(text);
  return true;
}

export const hasChatSender = () => sender !== null;

/** Whether replies will be read aloud (changes the instructions). */
export function setSpokenReplies(on: boolean): void {
  spoken = on;
}

/** Put the assistant's personality in front of the conversation. */
export function withPersonality<M extends { role: string; content: string }>(
  messages: M[],
): (M | { role: 'system'; content: string })[] {
  const { prompts } = useProfile.getState();
  const prompt = spoken ? prompts.voice : prompts.chat;
  if (!prompt || messages.some((m) => m.role === 'system')) return messages;
  return [{ role: 'system', content: prompt }, ...messages];
}
