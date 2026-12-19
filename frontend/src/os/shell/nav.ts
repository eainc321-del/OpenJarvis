import {
  Activity,
  Bell,
  Briefcase,
  Container,
  Cable,
  Blocks,
  Bot,
  Brain,
  CandlestickChart,
  CheckCheck,
  Droplet,
  Database,
  Gauge,
  LayoutGrid,
  Mail,
  MessageCircle,
  Clapperboard,
  RadioTower,
  ListChecks,
  MessageSquare,
  Rocket,
  ScrollText,
  Settings2,
  ShoppingBag,
  SlidersHorizontal,
  Share2,
  UsersRound,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  path: string;
  label: string;
  icon: LucideIcon;
  /** Shown only while this module is switched on. */
  module?: string;
  /** Show the number waiting for approval. */
  badge?: 'approvals' | 'notifications';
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
      { path: '/executive', label: 'Today and goals', icon: ListChecks },
      { path: '/memory', label: 'Memory', icon: Brain },
      { path: '/workforce', label: 'Workforce', icon: UsersRound },
      { path: '/agents', label: 'Agents', icon: Bot },
      { path: '/data-sources', label: 'Data sources', icon: Database },
    ],
  },
  {
    title: 'Inbox',
    items: [
      { path: '/email', label: 'Email', icon: Mail, module: 'email' },
      { path: '/whatsapp', label: 'WhatsApp', icon: MessageCircle, module: 'whatsapp' },
      { path: '/approvals', label: 'Approvals', icon: CheckCheck, badge: 'approvals' },
      { path: '/notifications', label: 'Notifications', icon: Bell, badge: 'notifications' },
    ],
  },
  {
    title: 'Business',
    items: [
      { path: '/ops', label: 'Operations', icon: Container, module: 'ops' },
      { path: '/store', label: 'Store', icon: ShoppingBag, module: 'store' },
    ],
  },
  {
    title: 'Create',
    items: [{ path: '/content', label: 'Content', icon: Clapperboard, module: 'content' }],
  },
  {
    title: 'Personal',
    items: [
      { path: '/markets', label: 'Markets', icon: CandlestickChart, module: 'markets' },
      { path: '/my-health', label: 'Health', icon: Droplet, module: 'health' },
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
    title: 'Settings',
    items: [
      { path: '/assistant', label: 'Assistant', icon: SlidersHorizontal },
      { path: '/workspaces', label: 'Workspaces', icon: Briefcase },
      { path: '/sharing', label: 'Sharing', icon: Share2 },
      { path: '/modules', label: 'Modules', icon: Blocks },
      { path: '/integrations', label: 'Integrations', icon: Cable },
      { path: '/background', label: 'Background', icon: RadioTower },
      { path: '/costs', label: 'AI costs', icon: Gauge },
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

/** In a shared hosted ALFRED (ADR 0021): never there, and owner-only pages. */
const HOSTED_NEVER = new Set(['/my-health']);
const OWNER_ONLY = new Set(['/agents', '/data-sources', '/dashboard', '/logs', '/assistant', '/background', '/costs', '/settings', '/get-started']);

export function shownInHosted(path: string, isOwner: boolean): boolean {
  if (HOSTED_NEVER.has(path)) return false;
  return isOwner || !OWNER_ONLY.has(path);
}
