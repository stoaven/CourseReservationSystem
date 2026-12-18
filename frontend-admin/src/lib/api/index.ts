import { goToForbidden, goToLogin, LOGIN_PATH } from "@/lib/auth";
import { queryClient } from "@/lib/query-client";
import { createApiClient } from "./client";

export { ApiError, isApiError, NETWORK_ERROR_MESSAGE } from "./client";

export const api = createApiClient({
	// Relative request URLs can only be built where a document exists (Vitest runs without one).
	baseUrl: typeof window === "undefined" ? "http://localhost" : undefined,
	onUnauthorized: () => {
		queryClient.clear();
		if (typeof window === "undefined") return;
		const { pathname, search } = window.location;
		if (!pathname.startsWith(LOGIN_PATH)) goToLogin(pathname + search);
	},
	onForbidden: () => {
		queryClient.clear();
		goToForbidden();
	},
});
