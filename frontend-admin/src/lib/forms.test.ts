import { describe, expect, it } from "vitest";
import { passwordSchema, phoneSchema, requiredString } from "./forms";

function messageOf(schema: { safeParse(value: string): { error?: { issues: { message: string }[] } } }, value: string) {
	const result = schema.safeParse(value);
	return result.error?.issues[0]?.message;
}

describe("forms", () => {
	it("requires a phone and caps its length like the backend", () => {
		expect(messageOf(phoneSchema, "")).toBe("请输入手机号");
		expect(messageOf(phoneSchema, "1".repeat(33))).toBe("手机号最多 32 个字符");
		expect(phoneSchema.safeParse("13900001099").success).toBe(true);
	});

	it("requires staff passwords to be 8–64 chars", () => {
		expect(messageOf(passwordSchema, "1234567")).toBe("密码至少 8 位");
		expect(messageOf(passwordSchema, "x".repeat(65))).toBe("密码最多 64 位");
		expect(passwordSchema.safeParse("00000000").success).toBe(true);
	});

	it("requiredString rejects blank input with the field name", () => {
		const schema = requiredString("姓名", 32);
		expect(messageOf(schema, "   ")).toBe("请输入姓名");
		expect(messageOf(schema, "名".repeat(33))).toBe("姓名最多 32 个字符");
		expect(schema.parse("  张三 ")).toBe("张三");
	});
});
