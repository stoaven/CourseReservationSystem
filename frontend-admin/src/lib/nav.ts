import {
	CalendarDays,
	ClipboardCheck,
	ClipboardList,
	House,
	type LucideIcon,
	Megaphone,
	Ship,
	Users,
} from "lucide-react";

export interface NavItem {
	title: string;
	to: string;
	icon: LucideIcon;
	exact?: boolean;
	desktopOnly?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
	{ title: "首页", to: "/", icon: House, exact: true },
	{ title: "艇型与艇台账", to: "/boats", icon: Ship },
	{ title: "成员管理", to: "/members", icon: Users },
	{ title: "可预约时间范围", to: "/hours", icon: CalendarDays, desktopOnly: true },
	{ title: "教练与档期", to: "/coaches", icon: ClipboardList, desktopOnly: true },
	{ title: "公告", to: "/announcements", icon: Megaphone },
	{ title: "考勤报表", to: "/attendance", icon: ClipboardCheck, desktopOnly: true },
];

/** 首页精确匹配，其余按路径前缀；取最长匹配。 */
export function activeNavHref(pathname: string): string {
	let active = "";
	for (const { to, exact } of NAV_ITEMS) {
		const onIt = exact ? pathname === to : pathname === to || pathname.startsWith(`${to}/`);
		if (onIt && to.length >= active.length) active = to;
	}
	return active;
}

export interface Crumb {
	label: string;
	href?: string;
}

const EDIT_ANNOUNCEMENT = /^\/announcements\/[^/]+\/edit$/;

export function navCrumbs(pathname: string): Crumb[] {
	if (EDIT_ANNOUNCEMENT.test(pathname)) return [{ label: "公告", href: "/announcements" }, { label: "编辑公告" }];
	const item = NAV_ITEMS.find((entry) => entry.to === activeNavHref(pathname));
	return [{ label: item?.title ?? "管理后台" }];
}
