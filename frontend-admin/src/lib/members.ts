import { z } from "zod";
import type { components } from "@/lib/api/schema";
import { PASSWORD_MAX, PASSWORD_MIN, PHONE_MAX, requiredString } from "@/lib/forms";
import type { StatusTone } from "@/lib/status";

export type MemberSummary = components["schemas"]["MemberSummary"];
export type MemberCreateBody = components["schemas"]["AdminMemberCreate"];
export type MemberUpdateBody = components["schemas"]["AdminMemberUpdate"];

export const DEFAULT_PASSWORD = "00000000";
export const STAFF_ROLE_BITS = 2 | 4;
export const MEMBER_NAME_MAX = 64;
export const NICKNAME_MAX = 64;
export const AVATAR_URL_MAX = 512;
export const EC_NAME_MAX = 64;
export const EC_RELATION_MAX = 32;

export const ROLE_FLAGS = [
	{ bit: 1, label: "会员" },
	{ bit: 2, label: "教练" },
	{ bit: 4, label: "管理" },
	{ bit: 8, label: "散客（预留）" },
];

export const GENDER_OPTIONS = [
	{ value: "", label: "未填" },
	{ value: "male", label: "男" },
	{ value: "female", label: "女" },
	{ value: "other", label: "其他" },
];

export const ID_TYPE_OPTIONS = [
	{ value: "id_card", label: "身份证" },
	{ value: "passport", label: "护照" },
];

export const EC_RELATION_OPTIONS = ["亲属", "朋友", "子女", "父母", "其他", "配偶"];

export const DEFAULT_PASSWORD_BADGE_TITLE = "带教练或管理权限的账号不能使用默认密码，请点「编辑」设置登录密码";
export const DEFAULT_PASSWORD_WARNING =
	"该账号仍在使用默认密码：带教练或管理权限的账号必须设置新的登录密码（至少 8 位）。";

export function bitsFromRoles(roles: number[]): number {
	return roles.reduce((bits, bit) => bits | bit, 0);
}

export function rolesFromBits(bits: number | null): number[] {
	const known = ROLE_FLAGS.map((f) => f.bit);
	return known.filter((bit) => (bits ?? 0) & bit);
}

export function isStaffRoles(roles: number[]): boolean {
	return roles.some((bit) => bit & STAFF_ROLE_BITS);
}

export interface MemberBadge {
	text: string;
	tone: StatusTone;
	title?: string;
}

const STATUS_TONE: Record<string, StatusTone> = { active: "ok", disabled: "bad", pending_bind: "mut" };

export function memberBadges(
	member: Pick<MemberSummary, "status" | "status_text" | "default_password">,
): MemberBadge[] {
	const badges: MemberBadge[] = [{ text: member.status_text, tone: STATUS_TONE[member.status] ?? "mut" }];
	if (member.default_password) badges.push({ text: "默认密码", tone: "bad", title: DEFAULT_PASSWORD_BADGE_TITLE });
	return badges;
}

export function passwordHint(mode: "create" | "edit"): string {
	return mode === "create"
		? "留空则使用默认密码；勾选教练或管理时必填（至少 8 位）。"
		: "至少 8 位，不能是默认密码。带教练或管理权限的账号若仍是默认密码，保存时必须设置。";
}

export function disableConfirmText(name: string): string {
	return `禁用后「${name}」无法预约课程，也无法登录小程序`;
}

export interface MemberFormValues {
	name: string;
	phone: string;
	id_type: string;
	id_number: string;
	nickname: string;
	gender: string;
	avatar_url: string;
	roles: number[];
	password: string;
	ec_name: string;
	ec_relation: string;
	ec_phone: string;
	clear_ec: boolean;
	membership_start: string;
	membership_end: string;
}

export type MemberFormMode = "create" | "edit";

const optionalText = (label: string, max: number) => z.string().trim().max(max, `${label}最多 ${max} 个字符`);

const formObject = (mode: MemberFormMode) =>
	z.object({
		name: requiredString("姓名", MEMBER_NAME_MAX),
		phone:
			mode === "create"
				? requiredString("手机号", PHONE_MAX)
				: z.string().trim().max(PHONE_MAX, `手机号最多 ${PHONE_MAX} 个字符`),
		id_type: z.enum(["id_card", "passport"], { message: "请选择证件类型" }),
		id_number: mode === "create" ? requiredString("证件号", 64) : optionalText("证件号", 64),
		nickname: optionalText("昵称", NICKNAME_MAX),
		gender: z.enum(["", "male", "female", "other"]),
		avatar_url: optionalText("头像链接", AVATAR_URL_MAX),
		roles: z.array(z.number()),
		password: z.string().trim().max(PASSWORD_MAX, `登录密码最多 ${PASSWORD_MAX} 位`),
		ec_name: optionalText("紧急联系人", EC_NAME_MAX),
		ec_relation: optionalText("关系", EC_RELATION_MAX),
		ec_phone: z.string().trim().max(PHONE_MAX, `紧急联系电话最多 ${PHONE_MAX} 个字符`),
		clear_ec: z.boolean(),
		membership_start: z.string(),
		membership_end: z.string(),
	});

type FormObject = z.infer<ReturnType<typeof formObject>>;
type RefineCtx = z.RefinementCtx;

function passwordIssue(mode: MemberFormMode, defaultPassword: boolean) {
	return (values: FormObject, ctx: RefineCtx) => {
		const password = values.password;
		let message = "";
		if (password === DEFAULT_PASSWORD) message = "登录密码不能使用默认密码";
		else if (password && password.length < PASSWORD_MIN) message = `登录密码至少 ${PASSWORD_MIN} 位`;
		else if (!password && isStaffRoles(values.roles) && (mode === "create" || defaultPassword))
			message = mode === "create" ? "带教练或管理权限的账号必须设置登录密码" : DEFAULT_PASSWORD_WARNING;
		if (message) ctx.addIssue({ code: "custom", path: ["password"], message });
	};
}

function contactIncomplete(values: FormObject, mode: MemberFormMode, hasEmergencyContact: boolean): boolean {
	const hasName = Boolean(values.ec_name);
	const hasPhone = Boolean(values.ec_phone);
	if (mode === "create") return hasName !== hasPhone;
	return (hasPhone && !hasName) || (hasName && !hasPhone && !hasEmergencyContact);
}

function contactIssue(mode: MemberFormMode, hasEmergencyContact: boolean) {
	return (values: FormObject, ctx: RefineCtx) => {
		if (values.clear_ec || !contactIncomplete(values, mode, hasEmergencyContact)) return;
		const field = values.ec_phone ? "ec_name" : "ec_phone";
		ctx.addIssue({ code: "custom", path: [field], message: "紧急联系人姓名与电话需同时填写" });
	};
}

function membershipIssue(values: FormObject, ctx: RefineCtx) {
	const { membership_start: start, membership_end: end } = values;
	if (Boolean(start) !== Boolean(end)) {
		ctx.addIssue({ code: "custom", path: ["membership_end"], message: "有效期起止需同时填写" });
	} else if (end && end < start) {
		ctx.addIssue({ code: "custom", path: ["membership_end"], message: "有效期结束日不能早于开始日" });
	}
}

export function memberFormSchema({
	mode,
	defaultPassword,
	hasEmergencyContact,
}: {
	mode: MemberFormMode;
	defaultPassword: boolean;
	hasEmergencyContact: boolean;
}) {
	return formObject(mode)
		.superRefine(passwordIssue(mode, defaultPassword))
		.superRefine(contactIssue(mode, hasEmergencyContact))
		.superRefine(membershipIssue);
}

export type MemberFormParsed = z.infer<ReturnType<typeof memberFormSchema>>;

export function toCreateBody(values: MemberFormParsed): MemberCreateBody {
	return {
		name: values.name,
		phone: values.phone,
		id_type: values.id_type,
		id_number: values.id_number,
		nickname: values.nickname || null,
		gender: values.gender || null,
		avatar_url: values.avatar_url || null,
		role_bits: bitsFromRoles(values.roles),
		password: values.password || null,
		ec_name: values.ec_name || null,
		ec_relation: values.ec_relation || null,
		ec_phone: values.ec_phone || null,
		membership_start: values.membership_start || null,
		membership_end: values.membership_end || null,
	};
}

export function toUpdateBody(values: MemberFormParsed): MemberUpdateBody {
	const { clear_ec } = values;
	return {
		name: values.name,
		phone: values.phone,
		id_type: values.id_type,
		id_number: values.id_number,
		nickname: values.nickname,
		gender: values.gender,
		avatar_url: values.avatar_url,
		role_bits: bitsFromRoles(values.roles),
		password: values.password,
		ec_name: clear_ec ? "" : values.ec_name,
		ec_relation: clear_ec ? "" : values.ec_relation,
		ec_phone: clear_ec ? "" : values.ec_phone,
		clear_ec,
		membership_start: values.membership_start || null,
		membership_end: values.membership_end || null,
	};
}

export function memberInfoRows(member: MemberSummary): [string, string][] {
	return [
		["ID", String(member.id)],
		["姓名", member.name],
		["昵称", member.nickname || "—"],
		["性别", member.gender_text || "—"],
		["手机号", member.phone_masked],
		["证件类型", member.id_type_text],
		["证件号", member.id_number_masked ?? "—"],
		["权限", member.role_tags.join("、") || "—"],
		["有效期", `${member.membership_start} ~ ${member.membership_end}`],
		["状态", member.status_text],
		["紧急联系人", member.ec_name || "—"],
		["紧急联系人关系", member.ec_relation || "—"],
		["紧急联系电话", member.ec_phone_masked || "—"],
		["安全须知", member.safety_confirmed ? "已确认" : "未确认"],
	];
}
