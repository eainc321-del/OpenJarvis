import {
  Activity,
  Blocks,
  Bot,
  CandlestickChart,
  CheckCheck,
  Database,
  LayoutGrid,
  MessageSquare,
  Rocket,
  ScrollText,
  Settings2,
  ShoppingBag,
  SlidersHorizontal,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  path: string;
  label: string;
  icon: LucideIcon;
  /** Shown only while this module is switched on. */
  module?: string;
  /** Show the number waiting for approval. */
  badge?: 'approvals';
}

export interface NavSection {
  title: string;
  items: NavItem[];
}

export const NAV: NavSection[] = [
  {
    title: 'Operate',
    items: [
      { path: '/', label: 'Command', icon: LayoutGrid },
      { path: '/chat', label: 'Chat', icon: MessageSquare },
      { path: '/agents', label: 'Agents', icon: Bot },
      { path: '/data-sources', label: 'Data sources', icon: Database },
    ],
  },
  {
    title: 'Business',
    items: [
      { path: '/store', label: 'Store', icon: ShoppingBag, module: 'store' },
      { path: '/approvals', label: 'Approvals', icon: CheckCheck, badge: 'approvals' },
    ],
  },
  {
    title: 'Personal',
    items: [{ path: '/markets', label: 'Markets', icon: CandlestickChart, module: 'markets' }],
  },
  {
    title: 'Insight',
    items: [
      { path: '/dashboard', label: 'Dashboard', icon: Activity },
      { path: '/logs', label: 'Logs', icon: ScrollText },
    ],
  },
  {
    title: 'Settings',
    items: [
      { path: '/assistant', label: 'Assistant', icon: SlidersHorizontal },
      { path: '/modules', label: 'Modules', icon: Blocks },
      { path: '/settings', label: 'System', icon: Settings2 },
      { path: '/get-started', label: 'Get started', icon: Rocket },
    ],
  },
];

export const titleFor = (pathname: string): string => {
  for (const section of NAV) {
    for (const item of section.items) {
      if (item.path === pathname) return item.label;
    }
  }
  return 'Command';
};
