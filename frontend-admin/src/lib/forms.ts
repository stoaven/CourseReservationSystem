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

export const dateRangeSchema = z
	.object({
		start: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "请填写开始日期"),
		end: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "请填写结束日期"),
	})
	.superRefine((range, ctx) => {
		if (range.end < range.start) {
			ctx.addIssue({ code: "custom", path: ["end"], message: "结束日期不能早于开始日期" });
		}
	});

/** 把 zod 的 issues 按字段收成 {字段: 第一条错误文案}。 */
export function collectFieldErrors(error: z.ZodError): Record<string, string> {
	const errors: Record<string, string> = {};
	for (const issue of error.issues) {
		const field = String(issue.path[0]);
		if (!(field in errors)) errors[field] = issue.message;
	}
	return errors;
}
