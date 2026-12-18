import { describe, expect, it } from "vitest";
import { ApiError } from "./api/client";
import { submitErrorMessage } from "./submit";

describe("submitErrorMessage", () => {
	it("shows the server message for a business error", () => {
		expect(submitErrorMessage(new ApiError(409, 409, "手机号已存在"))).toBe("手机号已存在");
	});

	it("tells the user nothing was saved when the network is down", () => {
		expect(submitErrorMessage(new ApiError(0, 0, "网络异常，请检查网络后重试"))).toBe(
			"网络异常，没有保存成功，请检查网络后重试",
		);
		expect(submitErrorMessage(new TypeError("Failed to fetch"))).toBe("网络异常，没有保存成功，请检查网络后重试");
	});

	it("falls back to a generic message for unknown errors", () => {
		expect(submitErrorMessage(undefined)).toBe("操作失败，请稍后重试");
	});
});
