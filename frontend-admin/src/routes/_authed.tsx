import type { ErrorComponentProps } from "@tanstack/react-router";
import { createFileRoute, Outlet, useNavigate } from "@tanstack/react-router";
import { ForbiddenPage } from "@/components/forbidden-page";
import { DefaultErrorComponent } from "@/components/router-defaults";
import { isApiError } from "@/lib/api";
import { LOGIN_PATH, loginRedirect } from "@/lib/auth";
import { meQuery, useLogout, useMe } from "@/lib/session";

export const Route = createFileRoute("/_authed")({
	beforeLoad: async ({ context, location }) => {
		try {
			return await context.queryClient.fetchQuery(meQuery);
		} catch (error) {
			if (isApiError(error, 401)) {
				throw loginRedirect(`/admin${location.href}`);
			}
			throw error;
		}
	},
	errorComponent: AuthedErrorComponent,
	component: AuthedLayout,
});

function AuthedLayout() {
	const { data: me } = useMe();
	const logout = useLogout();
	const navigate = useNavigate();

	return (
		<div className="flex min-h-screen flex-col">
			<header className="flex items-center justify-between border-b px-4 py-2">
				<span className="font-semibold">赛艇俱乐部 管理后台</span>
				<button
					type="button"
					className="text-muted-foreground text-sm"
					onClick={async () => {
						await logout.mutateAsync().catch(() => undefined);
						await navigate({ href: LOGIN_PATH });
					}}
				>
					{me?.name} · 退出
				</button>
			</header>
			<Outlet />
		</div>
	);
}

function AuthedErrorComponent({ error, reset }: ErrorComponentProps) {
	if (isApiError(error, 403)) return <ForbiddenPage />;
	return <DefaultErrorComponent error={error} reset={reset} />;
}
