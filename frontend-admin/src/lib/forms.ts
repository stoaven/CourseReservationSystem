import { z } from "zod";

export const PHONE_MAX = 32;
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 64;

export const phoneSchema = z.string().trim().min(1, "请输入手机号").max(PHONE_MAX, `手机号最多 ${PHONE_MAX} 个字符`);

export const passwordSchema = z
	.string()
	.min(PASSWORD_MIN, `密码至少 ${PASSWORD_MIN} 位`)
	.max(PASSWORD_MAX, `密码最多 ${PASSWORD_MAX} 位`);

export function requiredString(label: string, max: number) {
	return z.string().trim().min(1, `请输入${label}`).max(max, `${label}最多 ${max} 个字符`);
}
