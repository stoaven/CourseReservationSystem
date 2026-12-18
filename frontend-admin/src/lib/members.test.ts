import { describe, expect, it } from "vitest";
import {
	bitsFromRoles,
	DEFAULT_PASSWORD_BADGE_TITLE,
	DEFAULT_PASSWORD_WARNING,
	disableConfirmText,
	type MemberSummary,
	memberBadges,
	memberFormSchema,
	memberInfoRows,
	passwordHint,
	rolesFromBits,
	toCreateBody,
	toUpdateBody,
} from "./members";

const member = (over: Partial<MemberSummary> = {}): MemberSummary => ({
	id: 7,
	name: "张三",
	nickname: "张三",
	gender: "male",
	gender_text: "男",
	avatar_url: null,
	role_bits: 1,
	is_coach: false,
	is_admin: false,
	status: "active",
	membership_start: "2026-01-01",
	membership_end: "2026-12-31",
	safety_confirmed: true,
	ec_name: "李四",
	ec_relation: "父母",
	id_type: "id_card",
	id_number_masked: "110***********1234",
	phone_masked: "139****1234",
	role_tags: ["会员"],
	id_type_text: "身份证",
	status_text: "正常",
	default_password: false,
	has_emergency_contact: true,
	ec_phone_masked: "138****5678",
	...over,
});

const base = {
	name: "张三",
	phone: "13900001234",
	id_type: "id_card",
	id_number: "110101199001011234",
	nickname: "",
	gender: "",
	avatar_url: "",
	roles: [1],
	password: "",
	ec_name: "",
	ec_relation: "",
	ec_phone: "",
	clear_ec: false,
	membership_start: "",
	membership_end: "",
};

const create = (over: Record<string, unknown> = {}) =>
	memberFormSchema({ mode: "create", defaultPassword: false, hasEmergencyContact: false }).safeParse({
		...base,
		...over,
	});
const edit = (
	over: Record<string, unknown> = {},
	opts: Partial<{ defaultPassword: boolean; hasEmergencyContact: boolean }> = {},
) =>
	memberFormSchema({ mode: "edit", defaultPassword: false, hasEmergencyContact: false, ...opts }).safeParse({
		...base,
		...over,
	});

const issueAt = (
	result: { success: boolean; error?: { issues: { path: PropertyKey[]; message: string }[] } },
	field: string,
) => result.error?.issues.find((i) => i.path[0] === field)?.message;

describe("role bits", () => {
	it("converts between checkboxes and the bitmask", () => {
		expect(bitsFromRoles([1, 4])).toBe(5);
		expect(bitsFromRoles([])).toBe(0);
		expect(rolesFromBits(5)).toEqual([1, 4]);
		expect(rolesFromBits(null)).toEqual([]);
		expect(rolesFromBits(3)).toEqual([1, 2]);
	});
});

describe("memberBadges", () => {
	it("shows the status with its tone", () => {
		expect(memberBadges(member())).toEqual([{ text: "正常", tone: "ok" }]);
		expect(memberBadges(member({ status: "disabled", status_text: "已禁用" }))).toEqual([
			{ text: "已禁用", tone: "bad" },
		]);
		expect(memberBadges(member({ status: "pending_bind", status_text: "待绑定" }))).toEqual([
			{ text: "待绑定", tone: "mut" },
		]);
	});
	it("adds the default-password badge with the explanation", () => {
		expect(memberBadges(member({ default_password: true }))).toEqual([
			{ text: "正常", tone: "ok" },
			{ text: "默认密码", tone: "bad", title: DEFAULT_PASSWORD_BADGE_TITLE },
		]);
	});
});

describe("passwordHint", () => {
	it("explains the rule per mode", () => {
		expect(passwordHint("create")).toBe("留空则使用默认密码；勾选教练或管理时必填（至少 8 位）。");
		expect(passwordHint("edit")).toBe(
			"至少 8 位，不能是默认密码。带教练或管理权限的账号若仍是默认密码，保存时必须设置。",
		);
	});
});

describe("memberFormSchema password", () => {
	it("requires a password for staff accounts on create", () => {
		expect(issueAt(create({ roles: [1, 2] }), "password")).toBe("带教练或管理权限的账号必须设置登录密码");
		expect(issueAt(create({ roles: [1, 2], password: "abcd1234" }), "password")).toBeUndefined();
	});
	it("lets ordinary members fall back to the default password", () => {
		expect(create().success).toBe(true);
	});
	it("rejects the default password and bad lengths", () => {
		expect(issueAt(create({ password: "00000000" }), "password")).toBe("登录密码不能使用默认密码");
		expect(issueAt(create({ password: "short" }), "password")).toBe("登录密码至少 8 位");
		expect(issueAt(create({ password: "x".repeat(65) }), "password")).toBe("登录密码最多 64 位");
	});
	it("requires a new password when the account still uses the default one", () => {
		expect(issueAt(edit({ roles: [1, 4] }, { defaultPassword: true }), "password")).toBe(DEFAULT_PASSWORD_WARNING);
		expect(
			issueAt(edit({ roles: [1, 4], password: "abcd1234" }, { defaultPassword: true }), "password"),
		).toBeUndefined();
	});
	it("keeps an unchanged password acceptable for staff without the default", () => {
		expect(edit({ roles: [2] }).success).toBe(true);
	});
});

describe("memberFormSchema emergency contact", () => {
	it("wants both name and phone on create", () => {
		expect(issueAt(create({ ec_name: "李四" }), "ec_phone")).toBe("紧急联系人姓名与电话需同时填写");
		expect(issueAt(create({ ec_phone: "13800005678" }), "ec_name")).toBe("紧急联系人姓名与电话需同时填写");
		expect(create({ ec_name: "李四", ec_phone: "13800005678" }).success).toBe(true);
	});
	it("treats an empty phone as unchanged on edit unless clearing", () => {
		expect(issueAt(edit({ ec_phone: "13800005678" }), "ec_name")).toBe("紧急联系人姓名与电话需同时填写");
		expect(edit({ ec_name: "李四" }, { hasEmergencyContact: true }).success).toBe(true);
		expect(issueAt(edit({ ec_name: "李四" }), "ec_phone")).toBe("紧急联系人姓名与电话需同时填写");
		expect(edit({ ec_name: "x", clear_ec: true }).success).toBe(true);
	});
});

describe("memberFormSchema membership", () => {
	it("wants both dates in order", () => {
		expect(issueAt(create({ membership_start: "2026-01-01" }), "membership_end")).toBe("有效期起止需同时填写");
		expect(issueAt(create({ membership_start: "2026-02-01", membership_end: "2026-01-01" }), "membership_end")).toBe(
			"有效期结束日不能早于开始日",
		);
		expect(create({ membership_start: "2026-01-01", membership_end: "2026-01-01" }).success).toBe(true);
	});
});

describe("member request bodies", () => {
	it("builds a create body with nulls for blanks", () => {
		const parsed = create({
			ec_name: "李四",
			ec_relation: "父母",
			ec_phone: "13800005678",
			membership_start: "2026-01-01",
			membership_end: "2026-12-31",
		});
		expect(parsed.success && toCreateBody(parsed.data)).toEqual({
			name: "张三",
			phone: "13900001234",
			id_type: "id_card",
			id_number: "110101199001011234",
			nickname: null,
			gender: null,
			avatar_url: null,
			role_bits: 1,
			password: null,
			ec_name: "李四",
			ec_relation: "父母",
			ec_phone: "13800005678",
			membership_start: "2026-01-01",
			membership_end: "2026-12-31",
		});
	});
	it("builds an update body where blanks mean unchanged", () => {
		const parsed = edit({ clear_ec: true, roles: [1, 2, 4], phone: "", id_number: "" });
		expect(parsed.success && toUpdateBody(parsed.data)).toEqual({
			name: "张三",
			phone: "",
			id_type: "id_card",
			id_number: "",
			nickname: "",
			gender: "",
			avatar_url: "",
			role_bits: 7,
			password: "",
			ec_name: "",
			ec_relation: "",
			ec_phone: "",
			clear_ec: true,
			membership_start: null,
			membership_end: null,
		});
	});
});

describe("memberInfoRows", () => {
	it("lists the mobile info block with masked contact details only", () => {
		const rows = memberInfoRows(member());
		const map = Object.fromEntries(rows);
		expect(map["姓名"]).toBe("张三");
		expect(map["手机号"]).toBe("139****1234");
		expect(map["证件号"]).toBe("110***********1234");
		expect(map["紧急联系电话"]).toBe("138****5678");
		expect(map["有效期"]).toBe("2026-01-01 ~ 2026-12-31");
		expect(map["权限"]).toBe("会员");
		expect(JSON.stringify(rows)).not.toContain("13900001234");
	});
});

describe("disableConfirmText", () => {
	it("names the member and the consequences", () => {
		expect(disableConfirmText("张三")).toBe("禁用后「张三」无法预约课程，也无法登录小程序");
	});
});
