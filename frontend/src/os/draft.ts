// jarvis-os: hand a prompt typed on the Command screen to the chat input.
let pending = '';

export const setPendingDraft = (text: string): void => {
  pending = text;
};

export const takePendingDraft = (): string => {
  const text = pending;
  pending = '';
  return text;
};
