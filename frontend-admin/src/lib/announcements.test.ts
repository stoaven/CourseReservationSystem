import { describe, expect, it } from "vitest";
import {
	announcementFormSchema,
	deleteAnnouncementText,
	EMPTY_TEXT,
	publishedText,
	scopeText,
	toAnnouncementBody,
} from "./announcements";

describe("展示", () => {
	it("范围用可读文字，按艇型时带上艇型 code", () => {
		expect(scopeText("all", null)).toBe("全体");
		expect(scopeText("by_coach", null)).toBe("仅教练");
		expect(scopeText("by_boat_type", "2x")).toBe("按艇型（2x）");
		expect(scopeText("by_boat_type", null)).toBe("按艇型");
	});

	it("发布时间：未发布显示「未发布」，否则到分钟", () => {
		expect(publishedText(null)).toBe("未发布");
		expect(publishedText("2026-12-19T14:03:27")).toBe("2026-12-19 14:03");
		expect(publishedText("2026-12-19T14:03:27.123456")).toBe("2026-12-19 14:03");
	});

	it("空态与删除确认文案", () => {
		expect(EMPTY_TEXT).toBe("还没有公告");
		expect(deleteAnnouncementText("元旦训练安排")).toBe("将删除公告「元旦训练安排」，删除后不可恢复。");
	});
});

describe("announcementFormSchema", () => {
	const base = { title: "标题", body: "正文", scope_type: "all", scope_value: "", pinned: false, strong_alert: true };

	it("合法输入通过并保留两个开关", () => {
		const parsed = announcementFormSchema.safeParse(base);
		expect(parsed.success).toBe(true);
		if (parsed.success) {
			expect(parsed.data.pinned).toBe(false);
			expect(parsed.data.strong_alert).toBe(true);
		}
	});

	it("标题 / 正文去空白后不能为空", () => {
		const result = announcementFormSchema.safeParse({ ...base, title: "   ", body: "" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues.map((i) => i.path[0])).toEqual(["title", "body"]);
	});

	it("标题最多 128 字", () => {
		const result = announcementFormSchema.safeParse({ ...base, title: "长".repeat(129) });
		expect(result.success).toBe(false);
	});

	it("按艇型必须选艇型", () => {
		const result = announcementFormSchema.safeParse({ ...base, scope_type: "by_boat_type", scope_value: "" });
		expect(result.success).toBe(false);
		if (!result.success) expect(result.error.issues[0]?.path).toEqual(["scope_value"]);
		expect(announcementFormSchema.safeParse({ ...base, scope_type: "by_boat_type", scope_value: "2x" }).success).toBe(
			true,
		);
	});

	it("未知范围不合法", () => {
		expect(announcementFormSchema.safeParse({ ...base, scope_type: "members" }).success).toBe(false);
	});
});

describe("toAnnouncementBody", () => {
	it("空艇型标签转成 null", () => {
		expect(
			toAnnouncementBody({
				title: " t ",
				body: "b",
				scope_type: "all",
				scope_value: "",
				pinned: true,
				strong_alert: false,
			}),
		).toEqual({
			title: "t",
			body: "b",
			scope_type: "all",
			scope_value: null,
			pinned: true,
			strong_alert: false,
		});
	});
});

describe("表单初值", () => {
	it("新公告默认全体、不置顶、不强提醒；列表项回填时空的艇型标签转成空串", async () => {
		const { announcementFormOf, emptyAnnouncementForm } = await import("./announcements");
		expect(emptyAnnouncementForm()).toEqual({
			title: "",
			body: "",
			scope_type: "all",
			scope_value: "",
			pinned: false,
			strong_alert: false,
		});
		expect(
			announcementFormOf({
				title: "t",
				body: "b",
				scope_type: "by_boat_type",
				scope_value: null,
				pinned: true,
				strong_alert: false,
			} as never),
		).toEqual({
			title: "t",
			body: "b",
			scope_type: "by_boat_type",
			scope_value: "",
			pinned: true,
			strong_alert: false,
		});
	});
});
