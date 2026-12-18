import { z } from "zod";
import type { paths } from "@/lib/api/schema";

export type AnnouncementItem = NonNullable<
	paths["/api/admin/announcements"]["get"]["responses"][200]["content"]["application/json"]
>["items"][number];
export type AnnouncementBody = paths["/api/admin/announcements"]["post"]["requestBody"]["content"]["application/json"];

export const EMPTY_TEXT = "还没有公告";
export const TITLE_MAX = 128;

export const SCOPE_OPTIONS = [
	{ value: "all", label: "全体" },
	{ value: "by_coach", label: "仅教练" },
	{ value: "by_boat_type", label: "按艇型" },
] as const;

const SCOPE_LABEL: Record<string, string> = Object.fromEntries(SCOPE_OPTIONS.map((o) => [o.value, o.label]));

export function scopeText(scopeType: string, scopeValue: string | null | undefined): string {
	const label = SCOPE_LABEL[scopeType] ?? scopeType;
	return scopeValue ? `${label}（${scopeValue}）` : label;
}

export function publishedText(iso: string | null | undefined): string {
	if (!iso) return "未发布";
	return iso.slice(0, 16).replace("T", " ");
}

export function deleteAnnouncementText(title: string): string {
	return `将删除公告「${title}」，删除后不可恢复。`;
}

const announcementBase = z.object({
	title: z.string().trim().min(1, "请填写标题").max(TITLE_MAX, `标题最多 ${TITLE_MAX} 个字`),
	body: z.string().trim().min(1, "请填写正文"),
	scope_type: z.enum(["all", "by_coach", "by_boat_type"]),
	scope_value: z.string().default(""),
	pinned: z.boolean(),
	strong_alert: z.boolean(),
});

function scopeIssue(form: z.infer<typeof announcementBase>, ctx: z.RefinementCtx) {
	if (form.scope_type === "by_boat_type" && !form.scope_value) {
		ctx.addIssue({ code: "custom", path: ["scope_value"], message: "按艇型时请选择艇型" });
	}
}

export const announcementFormSchema = announcementBase.superRefine(scopeIssue);

export type AnnouncementForm = z.infer<typeof announcementFormSchema>;

export function toAnnouncementBody(form: AnnouncementForm): AnnouncementBody {
	return {
		title: form.title.trim(),
		body: form.body.trim(),
		scope_type: form.scope_type,
		scope_value: form.scope_value || null,
		pinned: form.pinned,
		strong_alert: form.strong_alert,
	};
}

export function emptyAnnouncementForm(): AnnouncementForm {
	return { title: "", body: "", scope_type: "all", scope_value: "", pinned: false, strong_alert: false };
}

export function announcementFormOf(
	item: Pick<AnnouncementItem, "title" | "body" | "scope_type" | "scope_value" | "pinned" | "strong_alert">,
): AnnouncementForm {
	return {
		title: item.title,
		body: item.body,
		scope_type: item.scope_type as AnnouncementForm["scope_type"],
		scope_value: item.scope_value ?? "",
		pinned: item.pinned,
		strong_alert: item.strong_alert,
	};
}
