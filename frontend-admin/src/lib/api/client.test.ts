import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient, NETWORK_ERROR_MESSAGE } from "./client";

function setup(respond: () => Response | Promise<Response>) {
	const fetchImpl = vi.fn(async (_input: Request) => respond());
	const onUnauthorized = vi.fn();
	const onForbidden = vi.fn();
	const client = createApiClient({ onUnauthorized, onForbidden, baseUrl: "http://app.local" }, fetchImpl);
	return { client, fetchImpl, onUnauthorized, onForbidden };
}

const envelope = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

describe("api client", () => {
	it("unwraps {code, message, data} and sends cookies", async () => {
		const { client, fetchImpl } = setup(() => envelope(200, { code: 0, message: "ok", data: { id: 1, name: "教练" } }));
		const { data, response } = await client.GET("/api/admin/me");
		expect(data).toEqual({ id: 1, name: "教练" });
		expect(response.status).toBe(200);
		const request = fetchImpl.mock.calls[0]?.[0];
		expect(request.url).toBe("http://app.local/api/admin/me");
		expect(request.credentials).toBe("include");
	});

	it("unwraps data for mutations too", async () => {
		const { client } = setup(() => envelope(200, { code: 0, message: "ok", data: { id: 9 } }));
		const { data } = await client.POST("/api/admin/announcements", { body: {} as never });
		expect(data).toEqual({ id: 9 });
	});

	it("passes a null data payload through", async () => {
		const { client } = setup(() => envelope(200, { code: 0, message: "ok", data: null }));
		const { data } = await client.GET("/api/admin/me");
		expect(data).toBeNull();
	});

	it("raises ApiError with the server message on 409", async () => {
		const { client, onUnauthorized, onForbidden } = setup(() =>
			envelope(409, { code: 40900, message: "同一开始时间已有窗口", data: null }),
		);
		const error = await client.GET("/api/admin/boats").catch((e) => e);
		expect(error).toBeInstanceOf(ApiError);
		expect(error).toMatchObject({ status: 409, code: 40900, message: "同一开始时间已有窗口" });
		expect(onUnauthorized).not.toHaveBeenCalled();
		expect(onForbidden).not.toHaveBeenCalled();
	});

	it("calls onUnauthorized on 401", async () => {
		const { client, onUnauthorized } = setup(() =>
			envelope(401, { code: 40100, message: "登录已过期，请重新登录", data: null }),
		);
		const error = await client.GET("/api/admin/members").catch((e) => e);
		expect(error).toMatchObject({ status: 401, message: "登录已过期，请重新登录" });
		expect(onUnauthorized).toHaveBeenCalledTimes(1);
	});

	it("calls onForbidden on 403", async () => {
		const { client, onForbidden } = setup(() => envelope(403, { code: 40300, message: "无权限", data: null }));
		await client.POST("/api/admin/announcements", { body: {} as never }).catch(() => undefined);
		expect(onForbidden).toHaveBeenCalledTimes(1);
	});

	it("turns a network failure into a readable message", async () => {
		const { client, onUnauthorized } = setup(() => Promise.reject(new TypeError("Failed to fetch")));
		const error = await client.GET("/api/admin/me").catch((e) => e);
		expect(error).toBeInstanceOf(ApiError);
		expect(error).toMatchObject({ status: 0, message: NETWORK_ERROR_MESSAGE });
		expect(onUnauthorized).not.toHaveBeenCalled();
	});

	it("falls back to the HTTP status when the body is not an envelope", async () => {
		const { client } = setup(() => new Response("<html>bad gateway</html>", { status: 502 }));
		const error = await client.GET("/api/admin/me").catch((e) => e);
		expect(error).toMatchObject({ status: 502, code: 502, message: "请求失败（502）" });
	});
});
