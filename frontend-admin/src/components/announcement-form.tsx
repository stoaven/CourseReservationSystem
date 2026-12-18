import { type FormEvent, useState } from "react";
import { Field, SubmitError } from "@/components/feedback";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import {
	announcementFormSchema,
	type AnnouncementForm as FormValues,
	SCOPE_OPTIONS,
	TITLE_MAX,
} from "@/lib/announcements";
import { collectFieldErrors } from "@/lib/forms";
import { useSubmit } from "@/lib/submit";

type FieldErrors = Record<string, string>;

/** 发布与编辑共用的公告表单：标题、正文、范围（按艇型时选艇型）、置顶、强提醒。 */
export function AnnouncementForm({
	initial,
	boatTypes,
	submitLabel,
	pendingLabel,
	onSubmit,
}: {
	initial: FormValues;
	boatTypes: { code: string }[];
	submitLabel: string;
	pendingLabel: string;
	onSubmit: (values: FormValues) => Promise<void>;
}) {
	const [values, setValues] = useState<FormValues>(initial);
	const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
	const byBoatType = values.scope_type === "by_boat_type";

	const submit = useSubmit({ mutationFn: onSubmit });

	function set<K extends keyof FormValues>(key: K, value: FormValues[K]) {
		setValues((prev) => ({ ...prev, [key]: value }));
	}

	function handleSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = announcementFormSchema.safeParse(values);
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void submit.run(parsed.data);
	}

	return (
		<form onSubmit={handleSubmit} className="flex flex-col gap-4" noValidate>
			{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
			<Field id="announcement-title" label="标题" error={fieldErrors.title}>
				<Input
					id="announcement-title"
					value={values.title}
					maxLength={TITLE_MAX}
					onChange={(e) => set("title", e.target.value)}
				/>
			</Field>
			<Field id="announcement-body" label="正文" error={fieldErrors.body}>
				<Textarea id="announcement-body" value={values.body} rows={5} onChange={(e) => set("body", e.target.value)} />
			</Field>
			<Field id="announcement-scope" label="范围" error={fieldErrors.scope_type}>
				<Select
					items={Object.fromEntries(SCOPE_OPTIONS.map((o) => [o.value, o.label]))}
					value={values.scope_type}
					onValueChange={(next) => next && set("scope_type", next as FormValues["scope_type"])}
				>
					<SelectTrigger id="announcement-scope" className="w-full">
						<SelectValue />
					</SelectTrigger>
					<SelectContent>
						{SCOPE_OPTIONS.map((o) => (
							<SelectItem key={o.value} value={o.value}>
								{o.label}
							</SelectItem>
						))}
					</SelectContent>
				</Select>
			</Field>
			{byBoatType && (
				<Field
					id="announcement-boat-type"
					label="艇型标签"
					error={fieldErrors.scope_value}
					hint="小程序会按这个艇型筛选公告"
				>
					<Select
						items={Object.fromEntries(boatTypes.map((t) => [t.code, t.code]))}
						value={values.scope_value}
						onValueChange={(next) => set("scope_value", next ?? "")}
					>
						<SelectTrigger id="announcement-boat-type" className="w-full">
							<SelectValue placeholder="请选择艇型" />
						</SelectTrigger>
						<SelectContent>
							{boatTypes.map((t) => (
								<SelectItem key={t.code} value={t.code}>
									{t.code}
								</SelectItem>
							))}
						</SelectContent>
					</Select>
				</Field>
			)}
			<div className="flex flex-wrap gap-6">
				<Label
					htmlFor="announcement-pinned"
					className="flex min-h-11 items-center gap-2 text-sm font-normal md:min-h-0"
				>
					<Checkbox
						id="announcement-pinned"
						checked={values.pinned}
						onCheckedChange={(checked) => set("pinned", checked === true)}
					/>
					置顶
				</Label>
				<Label
					htmlFor="announcement-strong"
					className="flex min-h-11 items-center gap-2 text-sm font-normal md:min-h-0"
				>
					<Checkbox
						id="announcement-strong"
						checked={values.strong_alert}
						onCheckedChange={(checked) => set("strong_alert", checked === true)}
					/>
					强提醒（下次登录弹出）
				</Label>
			</div>
			<div>
				<Button type="submit" disabled={submit.isPending}>
					{submit.isPending ? pendingLabel : submitLabel}
				</Button>
			</div>
		</form>
	);
}
