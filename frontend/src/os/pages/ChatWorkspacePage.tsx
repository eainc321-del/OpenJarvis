import { useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { ConversationList } from '../../components/Sidebar/ConversationList';
import { useAppStore } from '../../lib/store';
import { ChatPage } from '../../pages/ChatPage';
import { useCurrentWorkspace } from '../workspace/session';

/** Chat with this workspace's conversation history beside it. */
export function ChatWorkspacePage() {
  const [query, setQuery] = useState('');
  const workspace = useCurrentWorkspace();
  const messages = useAppStore((s) => s.messages);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const createConversation = useAppStore((s) => s.createConversation);

  return (
    <div className="flex h-full min-h-0">
      <aside
        className="hidden lg:flex flex-col w-[264px] shrink-0"
        style={{ borderRight: '1px solid var(--color-border)', background: 'rgba(11,16,21,0.6)' }}
      >
        <div className="flex items-center justify-between px-4 pt-4 pb-3">
          <div>
            <div className="jos-label">Chats</div>
            {workspace && (
              <div className="text-[13px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
                Only in {workspace.name}
              </div>
            )}
          </div>
          <button
            type="button"
            className="jos-btn h-8 px-2.5"
            onClick={() => messages.length > 0 && createConversation(selectedModel)}
            title="New chat"
            aria-label="New chat"
          >
            <Plus size={15} />
          </button>
        </div>
        <div className="px-3 pb-2">
          <div className="flex items-center gap-2 px-3 h-9 rounded-lg" style={{ border: '1px solid var(--color-border)', background: 'var(--color-input-bg)' }}>
            <Search size={14} style={{ color: 'var(--color-text-tertiary)' }} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search chats"
              className="flex-1 bg-transparent outline-none text-[14px]"
              style={{ color: 'var(--color-text)' }}
            />
          </div>
        </div>
        <div className="flex-1 overflow-y-auto px-2 pb-3">
          <ConversationList searchQuery={query} />
        </div>
      </aside>
      <div className="flex-1 min-w-0">
        <ChatPage />
      </div>
    </div>
  );
}
