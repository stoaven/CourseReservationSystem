import createClient from "openapi-fetch";
import type { paths } from "./schema";

export const NETWORK_ERROR_MESSAGE = "网络异常，请检查网络后重试";

export class ApiError extends Error {
	readonly status: number;
	readonly code: number;

	constructor(status: number, code: number, message: string) {
		super(message);
		this.name = "ApiError";
		this.status = status;
		this.code = code;
	}
}

export function isApiError(error: unknown, status?: number): error is ApiError {
	return error instanceof ApiError && (status === undefined || error.status === status);
}

interface Envelope<T> {
	code: number;
	message?: string;
	data?: T;
}

interface Hooks {
	onUnauthorized: () => void;
	onForbidden: () => void;
	baseUrl?: string;
}

export type ApiClient = ReturnType<typeof createApiClient>;

export function createApiClient(hooks: Hooks, fetchImpl?: (input: Request) => Promise<Response>) {
	const client = createClient<paths>({
		baseUrl: hooks.baseUrl,
		fetch: (input) => (fetchImpl ?? globalThis.fetch)(input),
		credentials: "include",
	});

	client.use({
		onError: ({ error }) => {
			if (error instanceof ApiError) return error;
			return new ApiError(0, 0, NETWORK_ERROR_MESSAGE);
		},
		onResponse: async ({ response }) => {
			if (response.status === 401) hooks.onUnauthorized();
			if (response.status === 403) hooks.onForbidden();

			const body = (await response
				.clone()
				.json()
				.catch(() => null)) as Envelope<unknown> | null;
			if (!response.ok || !body || typeof body !== "object" || body.code !== 0) {
				const detail = (body as { detail?: unknown } | null)?.detail;
				const message = body?.message ?? (typeof detail === "string" ? detail : `请求失败（${response.status}）`);
				throw new ApiError(response.status, body?.code ?? response.status, message);
			}
			return new Response(JSON.stringify(body.data === undefined ? null : body.data), {
				status: 200,
				headers: response.headers,
			});
		},
	});

	return client;
}
