import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { XIcon } from "lucide-react";
import { useState } from "react";
import { ConfirmDialog, Field, LoadError, PageSkeleton, SubmitError, SuccessNotice } from "@/components/feedback";
import { PageHeader, SectionHeading } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { hoursQuery } from "@/lib/api/hours";
import { collectFieldErrors } from "@/lib/forms";
import {
	DATED_DEFAULTS,
	DATED_EMPTY_TEXT,
	type DatedWindow,
	deleteExceptionText,
	deleteSlotText,
	deleteWindowText,
	EXCEPTION_EMPTY_TEXT,
	EXCEPTION_MODES,
	type ExceptionBody,
	type ExceptionView,
	exceptionFormSchema,
	exceptionTimeText,
	GENERATE_DAYS_DEFAULT,
	GENERATE_DAYS_MAX,
	GENERATE_DAYS_MIN,
	generatedText,
	generateFormSchema,
	HOURS_INTRO_1,
	HOURS_INTRO_2,
	type HoursData,
	SLOTS_EMPTY_TEXT,
	slotText,
	toExceptionBody,
	toWindowBody,
	UPCOMING_DAYS,
	type UpcomingSlot,
	WEEKDAY_LABELS,
	WEEKLY_DEFAULTS,
	WEEKLY_EMPTY_TEXT,
	type WindowBody,
	type WindowView,
	weekdaysWithWindows,
	windowFormSchema,
	windowText,
} from "@/lib/hours";
import { useNotice, useSubmit } from "@/lib/submit";
import { dateWithWeekday } from "@/lib/utils";

export const Route = createFileRoute("/_authed/hours")({
	component: HoursPage,
});

type Notify = (message: string) => void;
type FieldErrors = Record<string, string>;

/** 窗口 / 例外 / 时间片变动后刷新：首页的「今日可预约时段」也跟着变。 */
function invalidateHours(queryClient: QueryClient) {
	return Promise.all([
		queryClient.invalidateQueries({ queryKey: ["hours"] }),
		queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
	]);
}

function RemoveDialog<T>({
	item,
	title,
	describe,
	onRemove,
	onClose,
}: {
	item: T | null;
	title: string;
	describe: (item: T) => string;
	onRemove: (item: T) => Promise<void>;
	onClose: () => void;
}) {
	return (
		<ConfirmDialog
			open={item !== null}
			onOpenChange={(open) => {
				if (!open) onClose();
			}}
			title={title}
			description={item ? describe(item) : undefined}
			confirmText="删除"
			onConfirm={async () => {
				if (item) await onRemove(item);
			}}
		/>
	);
}

function HoursPage() {
	const hours = useQuery(hoursQuery);
	const notice = useNotice();

	return (
		<>
			<PageHeader title="可预约时间范围" subtitle="三层窗口、日期例外与时间片生成" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			{hours.isPending && <PageSkeleton />}
			{hours.error && <LoadError error={hours.error} onRetry={() => void hours.refetch()} />}
			{hours.data && (
				<div className="flex flex-col gap-8">
					<Card className="gap-4">
						<CardContent className="text-muted-foreground flex flex-col gap-2 text-sm leading-relaxed">
							<p>{HOURS_INTRO_1}</p>
							<p>{HOURS_INTRO_2}</p>
						</CardContent>
					</Card>

					<section className="flex flex-col gap-3">
						<SectionHeading title="① 按星期几设置（长期）" />
						<WeeklyCard groups={hours.data.weekly} notify={notice.show} />
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="② 按日期设置（临时）" />
						<DatedCard windows={hours.data.dated} notify={notice.show} />
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="③ 日期例外（单日）" />
						<ExceptionCard exceptions={hours.data.exceptions} notify={notice.show} />
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="生成时间片" />
						<GenerateCard notify={notice.show} />
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title={`未来 ${UPCOMING_DAYS} 天可约时段`} />
						<UpcomingCard days={hours.data.slot_days} notify={notice.show} />
					</section>
				</div>
			)}
		</>
	);
}

interface WeeklyValues {
	weekday: number;
	start_time: string;
	end_time: string;
}

function WeeklyCard({ groups, notify }: { groups: HoursData["weekly"]; notify: Notify }) {
	const queryClient = useQueryClient();
	const [values, setValues] = useState<WeeklyValues>({ weekday: 0, ...WEEKLY_DEFAULTS });
	const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
	const create = useSubmit({
		mutationFn: async (body: WindowBody) => {
			await api.POST("/api/admin/club-hours", { body });
		},
		onSuccess: async (_, body) => {
			await invalidateHours(queryClient);
			notify(`已新增 ${WEEKDAY_LABELS[body.weekday]} ${windowText(body)} 的窗口`);
		},
	});
	const [pending, setPending] = useState<{ window: WindowView; weekdayText: string } | null>(null);
	const rows = weekdaysWithWindows(groups);

	async function removeWindow({ window, weekdayText }: { window: WindowView; weekdayText: string }) {
		await api.DELETE("/api/admin/club-hours/{window_id}", { params: { path: { window_id: window.id } } });
		await invalidateHours(queryClient);
		notify(`已删除 ${weekdayText} ${windowText(window)} 的窗口`);
	}

	function onSubmit() {
		const parsed = windowFormSchema.safeParse({ ...values, valid_from: "", valid_to: "" });
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void create.run(toWindowBody(parsed.data));
	}

	return (
		<Card className="gap-4">
			<CardContent className="flex flex-col gap-4">
				<form
					onSubmit={(event) => {
						event.preventDefault();
						onSubmit();
					}}
					className="grid grid-cols-1 gap-3 md:grid-cols-[10rem_16rem_auto] md:items-start"
				>
					{create.errorMessage && (
						<div className="md:col-span-3">
							<SubmitError message={create.errorMessage} errorRef={create.errorRef} />
						</div>
					)}
					<WeekdaySelect
						id="weekly-weekday"
						value={values.weekday}
						onChange={(weekday) => setValues((v) => ({ ...v, weekday }))}
					/>
					<TimeRangeFields
						idPrefix="weekly"
						start={values.start_time}
						end={values.end_time}
						error={fieldErrors.end_time}
						onChange={(patch) => setValues((v) => ({ ...v, ...patch }))}
					/>
					<Button type="submit" disabled={create.isPending} className="md:mt-7 md:justify-self-start">
						{create.isPending ? "提交中…" : "新增窗口"}
					</Button>
				</form>

				<RemoveDialog
					item={pending}
					title="删除时间窗口"
					describe={({ window, weekdayText }) => deleteWindowText({ ...window, weekday_text: weekdayText })}
					onRemove={removeWindow}
					onClose={() => setPending(null)}
				/>
				{rows.length === 0 ? (
					<p className="text-muted-foreground text-sm">{WEEKLY_EMPTY_TEXT}</p>
				) : (
					<Table>
						<TableHeader>
							<TableRow>
								<TableHead className="w-24">星期</TableHead>
								<TableHead>时段</TableHead>
								<TableHead className="w-20">启用</TableHead>
							</TableRow>
						</TableHeader>
						<TableBody>
							{rows.map((group) => (
								<TableRow key={group.weekday}>
									<TableCell className="font-medium">{group.weekday_text}</TableCell>
									<TableCell>
										<div className="flex flex-wrap gap-2">
											{group.windows.map((window) => (
												<SlotChip
													key={window.id}
													text={windowText(window)}
													deleteLabel={`删除 ${group.weekday_text} ${windowText(window)} 的窗口`}
													onDelete={() => setPending({ window, weekdayText: group.weekday_text })}
													disabled={create.isPending}
												/>
											))}
										</div>
									</TableCell>
									<TableCell className={group.enabled ? undefined : "text-muted-foreground"}>
										{group.enabled ? "是" : "否"}
									</TableCell>
								</TableRow>
							))}
						</TableBody>
					</Table>
				)}
			</CardContent>
		</Card>
	);
}

interface DatedValues extends WeeklyValues {
	valid_from: string;
	valid_to: string;
}

function DatedCard({ windows, notify }: { windows: DatedWindow[]; notify: Notify }) {
	const queryClient = useQueryClient();
	const [values, setValues] = useState<DatedValues>({ weekday: 0, ...DATED_DEFAULTS, valid_from: "", valid_to: "" });
	const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
	const create = useSubmit({
		mutationFn: async (body: WindowBody) => {
			await api.POST("/api/admin/club-hours", { body });
		},
		onSuccess: async (_, body) => {
			await invalidateHours(queryClient);
			notify(`已新增 ${WEEKDAY_LABELS[body.weekday]} ${windowText(body)} 的日期窗口`);
		},
	});
	const [pending, setPending] = useState<DatedWindow | null>(null);

	async function removeWindow(window: DatedWindow) {
		await api.DELETE("/api/admin/club-hours/{window_id}", { params: { path: { window_id: window.id } } });
		await invalidateHours(queryClient);
		notify(`已删除 ${window.weekday_text} ${windowText(window)} 的日期窗口`);
	}

	function onSubmit() {
		const parsed = windowFormSchema.safeParse(values);
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void create.run(toWindowBody(parsed.data));
	}

	const deleteButton = (window: DatedWindow) => (
		<Button variant="outline" size="sm" disabled={create.isPending} onClick={() => setPending(window)}>
			删除
		</Button>
	);

	return (
		<Card className="gap-4">
			<CardDescription className="px-6">
				生效起止都必填；同一段生效日期里同一星期几、同一开始时间只能有一条窗口。
			</CardDescription>
			<CardContent className="flex flex-col gap-4">
				<form
					onSubmit={(event) => {
						event.preventDefault();
						onSubmit();
					}}
					className="grid grid-cols-1 gap-3 md:grid-cols-[16rem_10rem_16rem_auto] md:items-start"
				>
					{create.errorMessage && (
						<div className="md:col-span-4">
							<SubmitError message={create.errorMessage} errorRef={create.errorRef} />
						</div>
					)}
					<DateRangeFields
						idPrefix="dated"
						from={values.valid_from}
						to={values.valid_to}
						errors={fieldErrors}
						onChange={(patch) => setValues((v) => ({ ...v, ...patch }))}
					/>
					<WeekdaySelect
						id="dated-weekday"
						value={values.weekday}
						onChange={(weekday) => setValues((v) => ({ ...v, weekday }))}
					/>
					<TimeRangeFields
						idPrefix="dated"
						start={values.start_time}
						end={values.end_time}
						error={fieldErrors.end_time}
						onChange={(patch) => setValues((v) => ({ ...v, ...patch }))}
					/>
					<Button type="submit" disabled={create.isPending} className="md:mt-7 md:justify-self-start">
						{create.isPending ? "提交中…" : "新增日期窗口"}
					</Button>
				</form>

				<RemoveDialog
					item={pending}
					title="删除日期窗口"
					describe={deleteWindowText}
					onRemove={removeWindow}
					onClose={() => setPending(null)}
				/>
				{windows.length === 0 ? (
					<p className="text-muted-foreground text-sm">{DATED_EMPTY_TEXT}</p>
				) : (
					<>
						<Table className="hidden md:table">
							<TableHeader>
								<TableRow>
									<TableHead>生效起</TableHead>
									<TableHead>生效止</TableHead>
									<TableHead>星期</TableHead>
									<TableHead>时段</TableHead>
									<TableHead>启用</TableHead>
									<TableHead className="text-right">操作</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{windows.map((window) => (
									<TableRow key={window.id}>
										<TableCell className="tabular-nums">{window.valid_from}</TableCell>
										<TableCell className="tabular-nums">{window.valid_to}</TableCell>
										<TableCell>{window.weekday_text}</TableCell>
										<TableCell className="tabular-nums">{windowText(window)}</TableCell>
										<TableCell className={window.enabled ? undefined : "text-muted-foreground"}>
											{window.enabled ? "是" : "否"}
										</TableCell>
										<TableCell className="text-right">{deleteButton(window)}</TableCell>
									</TableRow>
								))}
							</TableBody>
						</Table>
						<ul className="flex flex-col gap-2 md:hidden">
							{windows.map((window) => (
								<li key={window.id} className="flex flex-col gap-1 rounded-lg border px-3 py-2">
									<div className="flex items-center justify-between gap-2">
										<span className="font-medium tabular-nums">
											{window.weekday_text} {windowText(window)}
										</span>
										{deleteButton(window)}
									</div>
									<div className="text-muted-foreground text-sm tabular-nums">
										{window.valid_from} ～ {window.valid_to} · {window.enabled ? "启用" : "未启用"}
									</div>
								</li>
							))}
						</ul>
					</>
				)}
			</CardContent>
		</Card>
	);
}

interface ExceptionValues {
	date: string;
	mode: "closed" | "extra";
	start_time: string;
	end_time: string;
}

const EMPTY_EXCEPTION: ExceptionValues = { date: "", mode: "closed", start_time: "", end_time: "" };

function ExceptionCard({ exceptions, notify }: { exceptions: ExceptionView[]; notify: Notify }) {
	const queryClient = useQueryClient();
	const [values, setValues] = useState<ExceptionValues>(EMPTY_EXCEPTION);
	const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
	const create = useSubmit({
		mutationFn: async (body: ExceptionBody) => {
			await api.POST("/api/admin/club-hours/exceptions", { body });
		},
		onSuccess: async (_, body) => {
			await invalidateHours(queryClient);
			notify(`已新增 ${body.date} 的例外`);
			setValues(EMPTY_EXCEPTION);
		},
	});
	const [pending, setPending] = useState<ExceptionView | null>(null);

	async function removeException(exception: ExceptionView) {
		await api.DELETE("/api/admin/club-hours/exceptions/{exception_id}", {
			params: { path: { exception_id: exception.id } },
		});
		await invalidateHours(queryClient);
		notify(`已删除 ${exception.date} 的例外`);
	}
	const extra = values.mode === "extra";

	function onSubmit() {
		const parsed = exceptionFormSchema.safeParse(values);
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void create.run(toExceptionBody(parsed.data));
	}

	const deleteButton = (exception: ExceptionView) => (
		<Button variant="outline" size="sm" disabled={create.isPending} onClick={() => setPending(exception)}>
			删除
		</Button>
	);

	const rows = exceptions.map((exception) => (
		<TableRow key={exception.id}>
			<TableCell className="tabular-nums">{exception.date}</TableCell>
			<TableCell>{exception.mode_text}</TableCell>
			<TableCell className="tabular-nums">{exceptionTimeText(exception)}</TableCell>
			<TableCell className="text-right">{deleteButton(exception)}</TableCell>
		</TableRow>
	));

	return (
		<Card className="gap-4">
			<CardContent className="flex flex-col gap-4">
				<form
					onSubmit={(event) => {
						event.preventDefault();
						onSubmit();
					}}
					className="grid grid-cols-1 gap-3 md:grid-cols-[12rem_10rem_16rem_auto] md:items-start"
				>
					{create.errorMessage && (
						<div className="md:col-span-4">
							<SubmitError message={create.errorMessage} errorRef={create.errorRef} />
						</div>
					)}
					<Field id="exception-date" label="日期" error={fieldErrors.date}>
						<Input
							id="exception-date"
							type="date"
							value={values.date}
							onChange={(event) => setValues((v) => ({ ...v, date: event.target.value }))}
							required
						/>
					</Field>
					<Field id="exception-mode" label="类型">
						<Select
							items={Object.fromEntries(EXCEPTION_MODES.map((m) => [m.value, m.label]))}
							value={values.mode}
							onValueChange={(mode) => {
								if (mode) setValues((v) => ({ ...v, mode: mode as ExceptionValues["mode"] }));
							}}
						>
							<SelectTrigger id="exception-mode" className="w-full">
								<SelectValue />
							</SelectTrigger>
							<SelectContent>
								{EXCEPTION_MODES.map((m) => (
									<SelectItem key={m.value} value={m.value}>
										{m.label}
									</SelectItem>
								))}
							</SelectContent>
						</Select>
					</Field>
					<TimeRangeFields
						idPrefix="exception"
						label="时段（加开时填）"
						start={values.start_time}
						end={values.end_time}
						error={fieldErrors.end_time}
						disabled={!extra}
						onChange={(patch) => setValues((v) => ({ ...v, ...patch }))}
					/>
					<Button type="submit" disabled={create.isPending} className="md:mt-7 md:justify-self-start">
						{create.isPending ? "提交中…" : "新增例外"}
					</Button>
				</form>

				<RemoveDialog
					item={pending}
					title="删除日期例外"
					describe={deleteExceptionText}
					onRemove={removeException}
					onClose={() => setPending(null)}
				/>
				{exceptions.length === 0 ? (
					<p className="text-muted-foreground text-sm">{EXCEPTION_EMPTY_TEXT}</p>
				) : (
					<>
						<Table className="hidden md:table">
							<TableHeader>
								<TableRow>
									<TableHead>日期</TableHead>
									<TableHead>类型</TableHead>
									<TableHead>时段</TableHead>
									<TableHead className="text-right">操作</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>{rows}</TableBody>
						</Table>
						<ul className="flex flex-col gap-2 md:hidden">
							{exceptions.map((exception) => (
								<li key={exception.id} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2">
									<span className="flex flex-col gap-0.5">
										<span className="font-medium tabular-nums">{exception.date}</span>
										<span className="text-muted-foreground text-sm">
											{exception.mode_text} {exceptionTimeText(exception)}
										</span>
									</span>
									{deleteButton(exception)}
								</li>
							))}
						</ul>
					</>
				)}
			</CardContent>
		</Card>
	);
}

function GenerateCard({ notify }: { notify: Notify }) {
	const queryClient = useQueryClient();
	const [days, setDays] = useState(String(GENERATE_DAYS_DEFAULT));
	const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
	const [created, setCreated] = useState<number | null>(null);
	const generate = useSubmit({
		mutationFn: async (count: string) => {
			const { data } = await api.POST("/api/admin/slots/generate", { params: { query: { days: count } } });
			return data?.created ?? 0;
		},
		onSuccess: async (count) => {
			await invalidateHours(queryClient);
			setCreated(count);
			notify(generatedText(count));
		},
	});

	return (
		<Card className="gap-4">
			<CardDescription className="px-6">
				按当前三层配置生成未来 N 天的时间片；只增不删，已有的时间片不受影响。
			</CardDescription>
			<CardContent className="flex flex-col gap-3">
				<form
					onSubmit={(event) => {
						event.preventDefault();
						const parsed = generateFormSchema.safeParse({ days });
						if (!parsed.success) {
							setFieldErrors(collectFieldErrors(parsed.error));
							return;
						}
						setFieldErrors({});
						void generate.run(parsed.data.days);
					}}
					className="flex flex-wrap items-start gap-3"
				>
					<div className="w-40">
						<Field
							id="generate-days"
							label="生成未来天数"
							error={fieldErrors.days}
							hint={`${GENERATE_DAYS_MIN}–${GENERATE_DAYS_MAX}`}
						>
							<Input
								id="generate-days"
								type="number"
								min={GENERATE_DAYS_MIN}
								max={GENERATE_DAYS_MAX}
								value={days}
								onChange={(event) => setDays(event.target.value)}
								required
							/>
						</Field>
					</div>
					<Button type="submit" disabled={generate.isPending}>
						{generate.isPending ? "生成中…" : "立即生成"}
					</Button>
				</form>
				{generate.errorMessage && <SubmitError message={generate.errorMessage} errorRef={generate.errorRef} />}
				{created !== null && !generate.errorMessage && (
					<p className="text-muted-foreground text-sm" data-testid="generate-result">
						{generatedText(created)}
					</p>
				)}
			</CardContent>
		</Card>
	);
}

function UpcomingCard({ days, notify }: { days: HoursData["slot_days"]; notify: Notify }) {
	const queryClient = useQueryClient();
	const [pending, setPending] = useState<(UpcomingSlot & { date: string }) | null>(null);

	async function removeSlot(slot: UpcomingSlot & { date: string }) {
		await api.DELETE("/api/admin/slots/{slot_id}", { params: { path: { slot_id: slot.id } } });
		await invalidateHours(queryClient);
		notify(`已删除 ${slot.date} ${slotText(slot)} 的时间片`);
	}

	return (
		<Card className="gap-4">
			<CardDescription className="px-6">
				每天的时间片列表；还有「已预约」记录的时间片不显示删除叉，要先在考勤或约课列表里取消。
			</CardDescription>
			<CardContent className="flex flex-col gap-4">
				{days.length === 0 ? (
					<p className="text-muted-foreground text-sm">{SLOTS_EMPTY_TEXT}</p>
				) : (
					<Table>
						<TableHeader>
							<TableRow>
								<TableHead className="w-44">日期</TableHead>
								<TableHead>可约时段</TableHead>
							</TableRow>
						</TableHeader>
						<TableBody>
							{days.map((day) => (
								<TableRow key={day.date}>
									<TableCell className="whitespace-nowrap font-medium tabular-nums">
										{dateWithWeekday(day.date)}
									</TableCell>
									<TableCell>
										<div className="flex flex-wrap gap-2">
											{day.slots.map((slot) => (
												<SlotChip
													key={slot.id}
													text={slotText(slot)}
													deleteLabel={`删除 ${day.date} ${slotText(slot)} 的时间片`}
													onDelete={slot.deletable ? () => setPending({ ...slot, date: day.date }) : undefined}
												/>
											))}
										</div>
									</TableCell>
								</TableRow>
							))}
						</TableBody>
					</Table>
				)}
				<RemoveDialog
					item={pending}
					title="删除时间片"
					describe={(slot) => deleteSlotText(slot.date, slot)}
					onRemove={removeSlot}
					onClose={() => setPending(null)}
				/>
			</CardContent>
		</Card>
	);
}

function SlotChip({
	text,
	deleteLabel,
	onDelete,
	disabled = false,
}: {
	text: string;
	deleteLabel: string;
	onDelete?: () => void;
	disabled?: boolean;
}) {
	return (
		<span className="inline-flex items-center gap-0.5 rounded-md border pr-1 pl-2 text-sm tabular-nums">
			{text}
			{onDelete && (
				<Button
					variant="ghost"
					size="icon-xs"
					aria-label={deleteLabel}
					title="删除该时段"
					disabled={disabled}
					onClick={onDelete}
				>
					<XIcon />
				</Button>
			)}
		</span>
	);
}

function WeekdaySelect({ id, value, onChange }: { id: string; value: number; onChange: (weekday: number) => void }) {
	return (
		<Field id={id} label="星期">
			<Select
				items={Object.fromEntries(WEEKDAY_LABELS.map((label, index) => [String(index), label]))}
				value={String(value)}
				onValueChange={(next) => next && onChange(Number(next))}
			>
				<SelectTrigger id={id} className="w-full">
					<SelectValue />
				</SelectTrigger>
				<SelectContent>
					{WEEKDAY_LABELS.map((label, index) => (
						<SelectItem key={label} value={String(index)}>
							{label}
						</SelectItem>
					))}
				</SelectContent>
			</Select>
		</Field>
	);
}

function TimeRangeFields({
	idPrefix,
	label = "时段",
	start,
	end,
	error,
	disabled = false,
	onChange,
}: {
	idPrefix: string;
	label?: string;
	start: string;
	end: string;
	error?: string;
	disabled?: boolean;
	onChange: (patch: { start_time: string; end_time: string }) => void;
}) {
	return (
		<Field id={`${idPrefix}-start_time`} label={label} error={error}>
			<div className="flex items-center gap-2">
				<Input
					id={`${idPrefix}-start_time`}
					type="time"
					value={start}
					disabled={disabled}
					onChange={(event) => onChange({ start_time: event.target.value, end_time: end })}
					required
				/>
				<span className="text-muted-foreground">～</span>
				<Input
					id={`${idPrefix}-end_time`}
					type="time"
					value={end}
					disabled={disabled}
					onChange={(event) => onChange({ start_time: start, end_time: event.target.value })}
					required
				/>
			</div>
		</Field>
	);
}

function DateRangeFields({
	idPrefix,
	from,
	to,
	errors,
	onChange,
}: {
	idPrefix: string;
	from: string;
	to: string;
	errors: FieldErrors;
	onChange: (patch: { valid_from: string; valid_to: string }) => void;
}) {
	return (
		<Field id={`${idPrefix}-valid_from`} label="生效起止" error={errors.valid_to ?? errors.valid_from}>
			<div className="flex items-center gap-2">
				<Input
					id={`${idPrefix}-valid_from`}
					type="date"
					value={from}
					onChange={(event) => onChange({ valid_from: event.target.value, valid_to: to })}
					required
				/>
				<span className="text-muted-foreground">～</span>
				<Input
					id={`${idPrefix}-valid_to`}
					type="date"
					value={to}
					onChange={(event) => onChange({ valid_from: from, valid_to: event.target.value })}
					required
				/>
			</div>
		</Field>
	);
}
