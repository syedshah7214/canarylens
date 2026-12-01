import { BookOpen, FlaskConical, LayoutDashboard, Scale, type LucideIcon } from "lucide-react";

export interface NavItem { path: string; label: string; icon: LucideIcon; keywords: string }
export interface NavGroup { label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  { label: "CanaryLens", items: [
    { path: "/", label: "Overview", icon: LayoutDashboard, keywords: "home history stats runs" },
    { path: "/simulate", label: "Rollout Simulator", icon: FlaskConical, keywords: "simulate scenario canary rollout progressive delivery steps" },
    { path: "/judge", label: "Judge Your Data", icon: Scale, keywords: "judge metrics baseline canary json upload statistics" },
    { path: "/docs", label: "How It Works", icon: BookOpen, keywords: "docs statistics mann whitney argo rollouts cli github action" },
  ] },
];
export const ALL_NAV = NAV.flatMap((g) => g.items);
