import {
  Activity,
  Bot,
  Building2,
  Database,
  LayoutGrid,
  MessageSquare,
  Rocket,
  ScrollText,
  Settings2,
  SlidersHorizontal,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  path: string;
  label: string;
  icon: LucideIcon;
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
    title: 'Insight',
    items: [
      { path: '/dashboard', label: 'Dashboard', icon: Activity },
      { path: '/logs', label: 'Logs', icon: ScrollText },
    ],
  },
  {
    title: 'Workspace',
    items: [
      { path: '/workspace/assistant', label: 'Assistant settings', icon: SlidersHorizontal },
      { path: '/workspaces', label: 'Workspaces & people', icon: Building2 },
    ],
  },
  {
    title: 'System',
    items: [
      { path: '/settings', label: 'System settings', icon: Settings2 },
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
