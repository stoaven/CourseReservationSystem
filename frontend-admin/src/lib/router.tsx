import { createRouter } from "@tanstack/react-router";
import { NotFoundPage } from "@/components/not-found-page";
import { DefaultErrorComponent, DefaultPendingComponent } from "@/components/router-defaults";
import { queryClient } from "@/lib/query-client";
import { routeTree } from "@/routeTree.gen";

declare module "@tanstack/react-router" {
	interface Register {
		router: ReturnType<typeof getRouter>;
	}
}

export function getRouter(options: { history?: Parameters<typeof createRouter>[0]["history"] } = {}) {
	return createRouter({
		routeTree,
		basepath: "/admin",
		history: options.history,
		context: { queryClient },
		defaultPreload: "intent",
		defaultNotFoundComponent: NotFoundPage,
		defaultErrorComponent: DefaultErrorComponent,
		defaultPendingComponent: DefaultPendingComponent,
	});
}
