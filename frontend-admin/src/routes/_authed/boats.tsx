import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import type { FormEvent } from "react";
import { useRef, useState } from "react";
import {
	ConfirmDialog,
	FieldErrorText,
	LoadError,
	PageSkeleton,
	SubmitError,
	SuccessNotice,
} from "@/components/feedback";
import { PageHeader, SectionHeading } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import {
	Dialog,
	DialogContent,
	DialogDescription,
	DialogFooter,
	DialogHeader,
	DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
	Select,
	SelectContent,
	SelectGroup,
	SelectItem,
	SelectLabel,
	SelectTrigger,
	SelectValue,
} from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { boatsQuery, boatTypesQuery, unavailableQuery } from "@/lib/api/boats";
import {
	type Boat,
	type BoatType,
	boatFormSchema,
	boatStatusText,
	groupBoatsByType,
	localToday,
	type UnavailableItem,
	unavailableBoatGroups,
	unavailableDateText,
	unavailableFormSchema,
} from "@/lib/boats";
import { useNotice, useSubmit } from "@/lib/submit";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authed/boats")({
	component: BoatsPage,
});

type Notify = (message: string) => void;

/** 艇台账变了（新增 / 编辑 / 删除 / 不可用登记）后刷新所有派生数据。 */
function invalidateBoats(queryClient: QueryClient) {
	return Promise.all([
		queryClient.invalidateQueries({ queryKey: ["boats"] }),
		queryClient.invalidateQueries({ queryKey: ["boat-types"] }),
		queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
	]);
}

function collectFieldErrors(error: { issues: { path: PropertyKey[]; message: string }[] }): Record<string, string> {
	const errors: Record<string, string> = {};
	for (const issue of error.issues) {
		const field = String(issue.path[0]);
		if (!(field in errors)) errors[field] = issue.message;
	}
	return errors;
}

function BoatsPage() {
	const types = useQuery(boatTypesQuery);
	const boats = useQuery(boatsQuery);
	const unavailable = useQuery(unavailableQuery);
	const notice = useNotice();
	const unavailableRef = useRef<HTMLElement>(null);

	const error = types.error ?? boats.error ?? unavailable.error;
	const retryAll = () => {
		void types.refetch();
		void boats.refetch();
		void unavailable.refetch();
	};

	function scrollToUnavailable() {
		unavailableRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
	}

	return (
		<>
			<PageHeader title="艇型与艇台账" subtitle="艇型库存、当日不可用登记与逐条艇台账" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			{(types.isPending || boats.isPending || unavailable.isPending) && <PageSkeleton />}
			{error && <LoadError error={error} onRetry={retryAll} />}
			{types.data && boats.data && unavailable.data && (
				<div className="flex flex-col gap-8">
					<section className="flex flex-col gap-3">
						<SectionHeading title="艇型库存" />
						<BoatTypesCard types={types.data} />
					</section>

					<section ref={unavailableRef} className="flex scroll-mt-20 flex-col gap-3">
						<SectionHeading title="当日不可用的艇" />
						<UnavailableCard
							boats={boats.data}
							types={types.data}
							items={unavailable.data}
							onChanged={scrollToUnavailable}
							notify={notice.show}
						/>
					</section>

					<section className="flex flex-col gap-3">
						<SectionHeading title="逐条艇台账" />
						<LedgerCard boats={boats.data} types={types.data} notify={notice.show} />
					</section>
				</div>
			)}
		</>
	);
}

function BoatTypesCard({ types }: { types: BoatType[] }) {
	return (
		<Card className="gap-4">
			<CardHeader>
				<CardDescription>库存条数由下方逐条艇台账统计得出（在册可用艇数），新增或退役艇只后自动更新。</CardDescription>
			</CardHeader>
			<CardContent>
				<Table>
					<TableHeader>
						<TableRow>
							<TableHead>艇型</TableHead>
							<TableHead>名称</TableHead>
							<TableHead>座位</TableHead>
							<TableHead className="text-right">库存条数</TableHead>
						</TableRow>
					</TableHeader>
					<TableBody>
						{types.map((t) => (
							<TableRow key={t.id}>
								<TableCell className="font-medium">{t.code}</TableCell>
								<TableCell>{t.name}</TableCell>
								<TableCell className="w-24 tabular-nums">{t.seat_count}</TableCell>
								<TableCell className="text-right tabular-nums">{t.capacity}</TableCell>
							</TableRow>
						))}
					</TableBody>
				</Table>
			</CardContent>
		</Card>
	);
}

function UnavailableCard({
	boats,
	types,
	items,
	onChanged,
	notify,
}: {
	boats: Boat[];
	types: BoatType[];
	items: UnavailableItem[];
	onChanged: () => void;
	notify: Notify;
}) {
	const queryClient = useQueryClient();
	const today = localToday();
	const groups = unavailableBoatGroups(boats, types);
	const [boatId, setBoatId] = useState<string | null>(null);
	const [date, setDate] = useState(today);
	const [reason, setReason] = useState("");
	const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

	const register = useSubmit({
		mutationFn: async (body: { boat_id: number; date: string; reason: string | null }) => {
			await api.POST("/api/admin/boats/{boat_id}/unavailable", {
				params: { path: { boat_id: body.boat_id } },
				body: { date: body.date, reason: body.reason },
			});
		},
		onSuccess: async (_, body) => {
			await invalidateBoats(queryClient);
			setBoatId(null);
			setReason("");
			const code = boats.find((b) => b.id === body.boat_id)?.code ?? "该艇";
			notify(`已把 ${code} 设为 ${unavailableDateText(body.date)} 不可用`);
			onChanged();
		},
	});

	function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = unavailableFormSchema(today).safeParse({ boat_id: boatId ?? "", date, reason });
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void register.run(parsed.data);
	}

	async function restore(item: UnavailableItem) {
		await api.DELETE("/api/admin/boats/{boat_id}/unavailable", {
			params: { path: { boat_id: item.boat_id }, query: { date: item.date } },
		});
		await invalidateBoats(queryClient);
		notify(`已恢复 ${item.boat_code} 在 ${unavailableDateText(item.date)} 可用`);
	}

	return (
		<Card className="gap-4">
			<CardHeader>
				<CardDescription className="leading-relaxed">
					维修或损坏的艇在某一天不可用时登记在这里：当天这条艇的座位不再放出，会员约不到它。当天已经约在这条艇上的预约
					<b>不会自动取消</b>，需要另行处理（改艇或取消）。只列出今天及以后的记录。
				</CardDescription>
			</CardHeader>
			<CardContent className="flex flex-col gap-4">
				<form onSubmit={onSubmit} className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_1fr_auto] md:items-start">
					<div className="space-y-2">
						<Label htmlFor="unavailable-boat">艇</Label>
						<Select
							value={boatId}
							items={Object.fromEntries(groups.flatMap((group) => group.boats.map((b) => [String(b.id), b.code])))}
							onValueChange={(value) => setBoatId(value == null ? null : String(value))}
						>
							<SelectTrigger id="unavailable-boat" className="w-full">
								<SelectValue placeholder="请选择" />
							</SelectTrigger>
							<SelectContent>
								{groups.map((group) => (
									<SelectGroup key={group.typeCode}>
										<SelectLabel>{group.typeCode}</SelectLabel>
										{group.boats.map((b) => (
											<SelectItem key={b.id} value={String(b.id)}>
												{b.code}
											</SelectItem>
										))}
									</SelectGroup>
								))}
							</SelectContent>
						</Select>
						{fieldErrors.boat_id && <FieldErrorText>{fieldErrors.boat_id}</FieldErrorText>}
					</div>
					<div className="space-y-2">
						<Label htmlFor="unavailable-date">日期</Label>
						<Input
							id="unavailable-date"
							type="date"
							value={date}
							min={today}
							onChange={(e) => setDate(e.target.value)}
							required
						/>
						{fieldErrors.date && <FieldErrorText>{fieldErrors.date}</FieldErrorText>}
					</div>
					<div className="space-y-2">
						<Label htmlFor="unavailable-reason">原因（可选）</Label>
						<Input
							id="unavailable-reason"
							value={reason}
							maxLength={64}
							placeholder="如：维修"
							onChange={(e) => setReason(e.target.value)}
						/>
						{fieldErrors.reason && <FieldErrorText>{fieldErrors.reason}</FieldErrorText>}
					</div>
					<Button type="submit" disabled={register.isPending}>
						{register.isPending ? "提交中…" : "设为不可用"}
					</Button>
				</form>
				{register.errorMessage && <SubmitError message={register.errorMessage} errorRef={register.errorRef} />}

				{items.length === 0 ? (
					<p className="text-muted-foreground text-sm">今天及以后没有不可用的艇</p>
				) : (
					<>
						<Table className="hidden md:table">
							<TableHeader>
								<TableRow>
									<TableHead>日期</TableHead>
									<TableHead>艇号</TableHead>
									<TableHead>艇型</TableHead>
									<TableHead>原因</TableHead>
									<TableHead>当天预约</TableHead>
									<TableHead className="text-right">操作</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{items.map((item) => (
									<TableRow key={`${item.boat_id}-${item.date}`}>
										<TableCell className="whitespace-nowrap tabular-nums">{unavailableDateText(item.date)}</TableCell>
										<TableCell className="font-medium">{item.boat_code}</TableCell>
										<TableCell>{item.boat_type_code ?? "—"}</TableCell>
										<TableCell>{item.reason ?? "—"}</TableCell>
										<TableCell>
											{item.bookings > 0 ? (
												<span className="text-destructive text-sm font-medium">{item.bookings} 条，需另行处理</span>
											) : (
												"—"
											)}
										</TableCell>
										<TableCell className="text-right">
											<RestoreButton item={item} onRestore={restore} />
										</TableCell>
									</TableRow>
								))}
							</TableBody>
						</Table>
						<ul className="flex flex-col gap-2 md:hidden">
							{items.map((item) => (
								<li key={`${item.boat_id}-${item.date}`} className="flex flex-col gap-1 rounded-lg border px-3 py-2">
									<div className="flex items-center justify-between gap-2">
										<span className="font-medium">{item.boat_code}</span>
										<span className="text-muted-foreground text-sm tabular-nums">{unavailableDateText(item.date)}</span>
									</div>
									<div className="text-muted-foreground text-sm">
										{item.boat_type_code ?? "—"} · {item.reason ?? "—"}
									</div>
									{item.bookings > 0 && (
										<div className="text-destructive text-sm font-medium">{item.bookings} 条，需另行处理</div>
									)}
									<RestoreButton item={item} onRestore={restore} />
								</li>
							))}
						</ul>
					</>
				)}
			</CardContent>
		</Card>
	);
}

function RestoreButton({
	item,
	onRestore,
}: {
	item: UnavailableItem;
	onRestore: (item: UnavailableItem) => Promise<unknown>;
}) {
	const restore = useSubmit({ mutationFn: () => onRestore(item) });
	return (
		<div className="flex flex-col items-end gap-1">
			<Button variant="outline" size="sm" disabled={restore.isPending} onClick={() => void restore.run(undefined)}>
				{restore.isPending ? "恢复中…" : "恢复可用"}
			</Button>
			{restore.errorMessage && <FieldErrorText>{restore.errorMessage}</FieldErrorText>}
		</div>
	);
}

function LedgerCard({ boats, types, notify }: { boats: Boat[]; types: BoatType[]; notify: Notify }) {
	const queryClient = useQueryClient();
	const groups = groupBoatsByType(boats, types);
	const [createOpen, setCreateOpen] = useState(false);
	const [editing, setEditing] = useState<Boat | null>(null);
	const [viewing, setViewing] = useState<Boat | null>(null);
	const [deleting, setDeleting] = useState<Boat | null>(null);

	function saved(message: string) {
		notify(message);
		setCreateOpen(false);
		setEditing(null);
	}

	return (
		<Card className="gap-4">
			<CardContent className="flex flex-col gap-4">
				{boats.length === 0 && <p className="text-muted-foreground text-sm">暂无艇</p>}
				{groups.map((group) => (
					<div key={group.typeCode} className="flex flex-col gap-2">
						<div className="bg-muted/50 flex items-center justify-between rounded-md px-3 py-1.5 text-sm">
							<span className="font-medium">{group.typeCode}</span>
							<span className="text-muted-foreground">{group.boats.length} 条</span>
						</div>
						<Table className="hidden md:table">
							<TableHeader>
								<TableRow>
									<TableHead>编号</TableHead>
									<TableHead>状态</TableHead>
									<TableHead className="text-right">操作</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{group.boats.map((b) => (
									<TableRow key={b.id}>
										<TableCell className="font-medium">{b.code}</TableCell>
										<TableCell className={cn(b.status !== "in_service" && "text-muted-foreground")}>
											{boatStatusText(b.status)}
										</TableCell>
										<TableCell className="text-right">
											<div className="flex justify-end gap-2">
												<Button variant="outline" size="sm" onClick={() => setEditing(b)}>
													编辑
												</Button>
												<Button variant="outline" size="sm" onClick={() => setDeleting(b)}>
													删除
												</Button>
											</div>
										</TableCell>
									</TableRow>
								))}
							</TableBody>
						</Table>
						<ul className="flex flex-col gap-2 md:hidden">
							{group.boats.map((b) => (
								<li key={b.id} className="flex flex-col gap-1 rounded-lg border px-3 py-2">
									<button
										type="button"
										className="flex items-center justify-between gap-2 text-left"
										onClick={() => setViewing(b)}
									>
										<span className="font-medium">{b.code}</span>
										<span className={cn("text-sm", b.status !== "in_service" && "text-muted-foreground")}>
											{boatStatusText(b.status)}
										</span>
									</button>
									<div className="flex justify-end">
										<Button variant="outline" size="sm" onClick={() => setDeleting(b)}>
											删除
										</Button>
									</div>
								</li>
							))}
						</ul>
					</div>
				))}
				<div>
					<Button onClick={() => setCreateOpen(true)}>新增艇</Button>
				</div>
			</CardContent>

			<BoatFormDialog open={createOpen} onOpenChange={setCreateOpen} boat={null} types={types} onSaved={saved} />
			{editing && (
				<BoatFormDialog
					key={editing.id}
					open
					onOpenChange={(open) => {
						if (!open) setEditing(null);
					}}
					boat={editing}
					types={types}
					onSaved={saved}
				/>
			)}
			<BoatInfoDialog
				boat={viewing}
				onClose={() => setViewing(null)}
				onEdit={(b) => {
					setViewing(null);
					setEditing(b);
				}}
			/>
			<ConfirmDialog
				open={deleting !== null}
				onOpenChange={(open) => {
					if (!open) setDeleting(null);
				}}
				title="删除该艇"
				description={
					deleting ? (
						<>
							确定删除 <b>{deleting.code}</b>？删除后不可恢复。
						</>
					) : undefined
				}
				confirmText="删除"
				onConfirm={async () => {
					if (!deleting) return;
					await api.DELETE("/api/admin/boats/{boat_id}", { params: { path: { boat_id: deleting.id } } });
					await invalidateBoats(queryClient);
					const { code } = deleting;
					setDeleting(null);
					notify(`已删除 ${code}`);
				}}
			/>
		</Card>
	);
}

function BoatFormDialog({
	open,
	onOpenChange,
	boat,
	types,
	onSaved,
}: {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	boat: Boat | null;
	types: BoatType[];
	onSaved: (message: string) => void;
}) {
	const queryClient = useQueryClient();
	const [code, setCode] = useState(boat?.code ?? "");
	const [typeId, setTypeId] = useState<string | null>(boat ? String(boat.boat_type_id) : null);
	const [status, setStatus] = useState<"in_service" | "retired">(boat?.status === "retired" ? "retired" : "in_service");
	const [note, setNote] = useState(boat?.note ?? "");
	const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

	const submit = useSubmit({
		mutationFn: async (body: {
			code: string;
			boat_type_id: number;
			note: string | null;
			status: "in_service" | "retired";
		}) => {
			if (boat) {
				await api.PUT("/api/admin/boats/{boat_id}", { params: { path: { boat_id: boat.id } }, body });
			} else {
				await api.POST("/api/admin/boats", {
					body: { code: body.code, boat_type_id: body.boat_type_id, note: body.note },
				});
			}
		},
		onSuccess: async (_, body) => {
			await invalidateBoats(queryClient);
			onSaved(boat ? `已保存 ${body.code}` : `已新增 ${body.code}`);
			if (!boat) {
				setCode("");
				setTypeId(null);
				setStatus("in_service");
				setNote("");
			}
		},
	});

	function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = boatFormSchema.safeParse({ code, boat_type_id: typeId ?? "", note, status });
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			return;
		}
		setFieldErrors({});
		void submit.run(parsed.data);
	}

	function changeOpen(next: boolean) {
		if (submit.isPending) return;
		if (!next) {
			submit.reset();
			setFieldErrors({});
		}
		onOpenChange(next);
	}

	return (
		<Dialog open={open} onOpenChange={changeOpen}>
			<DialogContent className="sm:max-w-md">
				<DialogHeader>
					<DialogTitle>{boat ? "编辑艇" : "新增艇"}</DialogTitle>
					{!boat && <DialogDescription>登记一条新艇，编号不能与已有艇重复。</DialogDescription>}
				</DialogHeader>
				<form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
					{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
					<div className="space-y-2">
						<Label htmlFor="boat-code">艇编号 *</Label>
						<Input
							id="boat-code"
							value={code}
							maxLength={32}
							placeholder="如 1x-05"
							onChange={(e) => setCode(e.target.value)}
							aria-invalid={fieldErrors.code !== undefined}
						/>
						{fieldErrors.code && <FieldErrorText>{fieldErrors.code}</FieldErrorText>}
					</div>
					<div className="space-y-2">
						<Label htmlFor="boat-type">艇型 *</Label>
						<Select
							value={typeId}
							items={Object.fromEntries(types.map((t) => [String(t.id), `${t.code} · ${t.name}`]))}
							onValueChange={(value) => setTypeId(value == null ? null : String(value))}
						>
							<SelectTrigger id="boat-type" className="w-full" aria-invalid={fieldErrors.boat_type_id !== undefined}>
								<SelectValue placeholder="请选择" />
							</SelectTrigger>
							<SelectContent>
								{types.map((t) => (
									<SelectItem key={t.id} value={String(t.id)}>
										{t.code} · {t.name}
									</SelectItem>
								))}
							</SelectContent>
						</Select>
						{fieldErrors.boat_type_id && <FieldErrorText>{fieldErrors.boat_type_id}</FieldErrorText>}
					</div>
					{boat && (
						<div className="space-y-2">
							<Label htmlFor="boat-status">状态</Label>
							<Select
								value={status}
								items={{ in_service: "可用", retired: "停用" }}
								onValueChange={(value) => setStatus(value === "retired" ? "retired" : "in_service")}
							>
								<SelectTrigger id="boat-status" className="w-full">
									<SelectValue />
								</SelectTrigger>
								<SelectContent>
									<SelectItem value="in_service">可用</SelectItem>
									<SelectItem value="retired">停用</SelectItem>
								</SelectContent>
							</Select>
						</div>
					)}
					<div className="space-y-2">
						<Label htmlFor="boat-note">备注（可选）</Label>
						<Input
							id="boat-note"
							value={note}
							maxLength={64}
							placeholder="选填"
							onChange={(e) => setNote(e.target.value)}
							aria-invalid={fieldErrors.note !== undefined}
						/>
						{fieldErrors.note && <FieldErrorText>{fieldErrors.note}</FieldErrorText>}
					</div>
					<DialogFooter>
						<Button type="button" variant="outline" onClick={() => changeOpen(false)} disabled={submit.isPending}>
							取消
						</Button>
						<Button type="submit" disabled={submit.isPending}>
							{submit.isPending ? "保存中…" : "确定"}
						</Button>
					</DialogFooter>
				</form>
			</DialogContent>
		</Dialog>
	);
}

function BoatInfoDialog({
	boat,
	onClose,
	onEdit,
}: {
	boat: Boat | null;
	onClose: () => void;
	onEdit: (boat: Boat) => void;
}) {
	const rows = boat
		? [
				["编号", boat.code],
				["艇型", boat.boat_type_code ?? "—"],
				["状态", boatStatusText(boat.status)],
				["备注", boat.note || "—"],
			]
		: [];
	return (
		<Dialog open={boat !== null} onOpenChange={(open) => !open && onClose()}>
			<DialogContent className="sm:max-w-md">
				<DialogHeader>
					<DialogTitle>艇支详情</DialogTitle>
				</DialogHeader>
				<dl className="flex flex-col gap-2">
					{rows.map(([label, value]) => (
						<div key={label} className="flex justify-between gap-4 text-sm">
							<dt className="text-muted-foreground">{label}</dt>
							<dd className="text-right">{value}</dd>
						</div>
					))}
				</dl>
				<DialogFooter>
					<Button type="button" variant="outline" onClick={onClose}>
						关闭
					</Button>
					<Button type="button" onClick={() => boat && onEdit(boat)}>
						编辑
					</Button>
				</DialogFooter>
			</DialogContent>
		</Dialog>
	);
}
