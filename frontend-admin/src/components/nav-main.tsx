import { Link, useLocation } from "@tanstack/react-router";
import {
	SidebarGroup,
	SidebarGroupLabel,
	SidebarMenu,
	SidebarMenuButton,
	SidebarMenuItem,
	useSidebar,
} from "@/components/ui/sidebar";
import { activeNavHref, type NavItem } from "@/lib/nav";

// 抽屉里的点击目标不小于 44px；桌面保持参考前端的 32px。
const TOUCH_TARGET = "min-h-11 md:min-h-0";

export function NavMain({ label, items }: { label: string; items: NavItem[] }) {
	const { setOpenMobile } = useSidebar();
	const { pathname } = useLocation();
	const activeHref = activeNavHref(pathname);

	return (
		<SidebarGroup>
			<SidebarGroupLabel>{label}</SidebarGroupLabel>
			<SidebarMenu>
				{items.map((item) => (
					<SidebarMenuItem key={item.to}>
						<SidebarMenuButton
							render={<Link to={item.to} onClick={() => setOpenMobile(false)} />}
							tooltip={item.title}
							isActive={item.to === activeHref}
							className={item.desktopOnly ? "hidden md:flex" : TOUCH_TARGET}
						>
							<item.icon />
							<span>{item.title}</span>
						</SidebarMenuButton>
					</SidebarMenuItem>
				))}
			</SidebarMenu>
		</SidebarGroup>
	);
}
