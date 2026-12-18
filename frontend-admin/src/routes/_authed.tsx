import type { ErrorComponentProps } from "@tanstack/react-router";
import { createFileRoute, Outlet } from "@tanstack/react-router";
import { AppShell, PageContent } from "@/components/app-shell";
import { AppSidebar } from "@/components/app-sidebar";
import { ForbiddenPage } from "@/components/forbidden-page";
import { DefaultErrorComponent } from "@/components/router-defaults";
import { SiteHeader } from "@/components/site-header";
import { isApiError } from "@/lib/api";
import { loginRedirect } from "@/lib/auth";
import { meQuery } from "@/lib/session";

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
	return (
		<AppShell sidebar={<AppSidebar />} header={<SiteHeader />}>
			<PageContent>
				<Outlet />
			</PageContent>
		</AppShell>
	);
}

function AuthedErrorComponent({ error, reset }: ErrorComponentProps) {
	if (isApiError(error, 403)) return <ForbiddenPage />;
	return <DefaultErrorComponent error={error} reset={reset} />;
}
