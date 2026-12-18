import { Link, useNavigate } from "@tanstack/react-router";
import { LogOut, Waves } from "lucide-react";
import { NavMain } from "@/components/nav-main";
import {
	Sidebar,
	SidebarContent,
	SidebarFooter,
	SidebarHeader,
	SidebarMenu,
	SidebarMenuButton,
	SidebarMenuItem,
	useSidebar,
} from "@/components/ui/sidebar";
import { LOGIN_PATH } from "@/lib/auth";
import { NAV_ITEMS } from "@/lib/nav";
import { useLogout, useMe } from "@/lib/session";

export function AppSidebar() {
	const { setOpenMobile } = useSidebar();
	const { data: me } = useMe();
	const logout = useLogout();
	const navigate = useNavigate();

	return (
		<Sidebar variant="inset">
			<SidebarHeader>
				<SidebarMenu>
					<SidebarMenuItem>
						<SidebarMenuButton size="lg" render={<Link to="/" onClick={() => setOpenMobile(false)} />}>
							<div className="bg-sidebar-primary text-sidebar-primary-foreground flex aspect-square size-8 items-center justify-center rounded-lg">
								<Waves className="size-4" />
							</div>
							<div className="grid flex-1 text-left text-sm leading-tight">
								<span className="truncate font-semibold">赛艇俱乐部</span>
								<span className="truncate text-xs">管理后台</span>
							</div>
						</SidebarMenuButton>
					</SidebarMenuItem>
				</SidebarMenu>
			</SidebarHeader>
			<SidebarContent>
				<NavMain label="管理" items={NAV_ITEMS} />
			</SidebarContent>
			<SidebarFooter>
				<SidebarMenu>
					<SidebarMenuItem>
						<div className="text-muted-foreground px-2 py-1.5 text-xs group-data-[collapsible=icon]:hidden">
							当前操作人：<span className="text-sidebar-foreground font-medium">{me?.name}</span>
						</div>
					</SidebarMenuItem>
					<SidebarMenuItem>
						<SidebarMenuButton
							tooltip="退出登录"
							className="min-h-11 md:min-h-0"
							onClick={async () => {
								await logout.mutateAsync().catch(() => undefined);
								await navigate({ href: LOGIN_PATH });
							}}
						>
							<LogOut />
							<span>退出登录</span>
						</SidebarMenuButton>
					</SidebarMenuItem>
				</SidebarMenu>
			</SidebarFooter>
		</Sidebar>
	);
}
