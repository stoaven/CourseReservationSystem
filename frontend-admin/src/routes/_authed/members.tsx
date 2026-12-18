import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import {
	ConfirmDialog,
	FieldErrorText,
	LoadError,
	PageSkeleton,
	SubmitError,
	SuccessNotice,
} from "@/components/feedback";
import { PageHeader } from "@/components/page-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { memberDetailQuery, membersQuery } from "@/lib/api/members";
import { PHONE_MAX } from "@/lib/forms";
import {
	AVATAR_URL_MAX,
	DEFAULT_PASSWORD_WARNING,
	disableConfirmText,
	EC_NAME_MAX,
	EC_RELATION_OPTIONS,
	GENDER_OPTIONS,
	ID_TYPE_OPTIONS,
	MEMBER_NAME_MAX,
	type MemberFormMode,
	type MemberFormParsed,
	type MemberSummary,
	memberBadges,
	memberFormSchema,
	memberInfoRows,
	passwordHint,
	ROLE_FLAGS,
	rolesFromBits,
	toCreateBody,
	toUpdateBody,
} from "@/lib/members";
import { STATUS_TONE_CLASS } from "@/lib/status";
import { useNotice, useSubmit } from "@/lib/submit";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authed/members")({
	// 没带 q 时不要补成空串：否则路由会把 URL 改写成 ?q= 再重新加载
	validateSearch: (search: Record<string, unknown> | undefined): { q?: string } => ({
		q: typeof search?.q === "string" && search.q ? search.q : undefined,
	}),
	component: MembersPage,
});

type Notify = (message: string) => void;

const NONE = "none";

function invalidateMembers(queryClient: QueryClient) {
	return queryClient.invalidateQueries({ queryKey: ["members"] });
}

function collectFieldErrors(error: { issues: { path: PropertyKey[]; message: string }[] }): Record<string, string> {
	const errors: Record<string, string> = {};
	for (const issue of error.issues) {
		const field = String(issue.path[0]);
		if (!(field in errors)) errors[field] = issue.message;
	}
	return errors;
}

async function setMemberStatus(queryClient: QueryClient, member: MemberSummary, status: "active" | "disabled") {
	await api.POST("/api/admin/members/{member_id}/status", {
		params: { path: { member_id: member.id } },
		body: { status },
	});
	await invalidateMembers(queryClient);
}

function MembersPage() {
	const q = Route.useSearch().q ?? "";
	const navigate = Route.useNavigate();
	const members = useQuery(membersQuery(q));
	const notice = useNotice();
	const queryClient = useQueryClient();
	const [draft, setDraft] = useState(q);
	const [createOpen, setCreateOpen] = useState(false);
	const [editing, setEditing] = useState<MemberSummary | null>(null);
	const [viewing, setViewing] = useState<MemberSummary | null>(null);
	const [disabling, setDisabling] = useState<MemberSummary | null>(null);

	useEffect(() => setDraft(q), [q]);

	function search(next: string) {
		void navigate({ search: { q: next }, replace: true });
	}

	function enable(member: MemberSummary) {
		return setMemberStatus(queryClient, member, "active").then(() => notice.show(`已启用 ${member.name}`));
	}

	function saved(message: string) {
		notice.show(message);
		setCreateOpen(false);
		setEditing(null);
	}

	const error = members.error;

	return (
		<>
			<PageHeader title="成员管理" subtitle="成员档案、权限与登录密码、启用 / 禁用" />
			{notice.notice && <SuccessNotice>{notice.notice}</SuccessNotice>}
			{members.isPending && <PageSkeleton />}
			{error && <LoadError error={error} onRetry={() => void members.refetch()} />}
			{members.data && (
				<Card className="gap-4">
					<CardContent className="flex flex-col gap-4">
						<div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
							<form
								onSubmit={(e) => {
									e.preventDefault();
									search(draft.trim());
								}}
								className="flex w-full items-center gap-2 md:w-auto"
							>
								<Input
									id="member-q"
									value={draft}
									maxLength={64}
									placeholder="搜索姓名或手机号"
									onChange={(e) => setDraft(e.target.value)}
									className="w-full md:w-64"
								/>
								<Button type="submit" variant="outline">
									搜索
								</Button>
								{q && (
									<Button
										type="button"
										variant="ghost"
										onClick={() => {
											setDraft("");
											search("");
										}}
									>
										清除
									</Button>
								)}
							</form>
							<Button onClick={() => setCreateOpen(true)}>新增成员</Button>
						</div>

						{members.data.length === 0 ? (
							<p className="text-muted-foreground text-sm">{q ? "没有匹配的成员" : "暂无成员"}</p>
						) : (
							<>
								<Table className="hidden md:table">
									<TableHeader>
										<TableRow>
											<TableHead className="w-16">ID</TableHead>
											<TableHead>姓名</TableHead>
											<TableHead className="w-16">性别</TableHead>
											<TableHead>权限</TableHead>
											<TableHead>有效期</TableHead>
											<TableHead>状态</TableHead>
											<TableHead className="text-right">操作</TableHead>
										</TableRow>
									</TableHeader>
									<TableBody>
										{members.data.map((m) => (
											<TableRow key={m.id}>
												<TableCell className="text-muted-foreground tabular-nums">{m.id}</TableCell>
												<TableCell className="font-medium">{m.name}</TableCell>
												<TableCell>{m.gender_text || "—"}</TableCell>
												<TableCell>
													<RoleTags member={m} />
												</TableCell>
												<TableCell className="whitespace-nowrap tabular-nums">
													{m.membership_start} ~ {m.membership_end}
												</TableCell>
												<TableCell>
													<StatusBadges member={m} />
												</TableCell>
												<TableCell className="text-right">
													<div className="flex justify-end gap-2">
														<Button variant="outline" size="sm" onClick={() => setEditing(m)}>
															编辑
														</Button>
														<DisableButton member={m} onDisable={() => setDisabling(m)} />
														<EnableButton member={m} onEnable={enable} />
													</div>
												</TableCell>
											</TableRow>
										))}
									</TableBody>
								</Table>
								<ul className="flex flex-col gap-2 md:hidden">
									{members.data.map((m) => (
										<li key={m.id}>
											<button
												type="button"
												className="flex w-full flex-col gap-1 rounded-lg border px-3 py-2 text-left"
												onClick={() => setViewing(m)}
											>
												<span className="flex items-center justify-between gap-2">
													<span className="font-medium">{m.name}</span>
													<StatusBadges member={m} />
												</span>
												<span className="text-muted-foreground text-sm">
													{m.role_tags.join("、") || "—"} · {m.membership_start} ~ {m.membership_end}
												</span>
											</button>
										</li>
									))}
								</ul>
							</>
						)}
					</CardContent>
				</Card>
			)}

			<MemberFormDialog open={createOpen} onOpenChange={setCreateOpen} member={null} onSaved={saved} />
			{editing && (
				<MemberFormDialog
					key={editing.id}
					open
					onOpenChange={(open) => {
						if (!open) setEditing(null);
					}}
					member={editing}
					onSaved={saved}
				/>
			)}
			<MemberInfoDialog
				member={viewing}
				onClose={() => setViewing(null)}
				onEdit={(m) => {
					setViewing(null);
					setEditing(m);
				}}
				onDisable={(m) => {
					setViewing(null);
					setDisabling(m);
				}}
				onEnable={enable}
			/>
			<ConfirmDialog
				open={disabling !== null}
				onOpenChange={(open) => {
					if (!open) setDisabling(null);
				}}
				title="禁用成员"
				description={disabling ? disableConfirmText(disabling.name) : undefined}
				confirmText="禁用"
				onConfirm={async () => {
					if (!disabling) return;
					const target = disabling;
					await setMemberStatus(queryClient, target, "disabled");
					setDisabling(null);
					notice.show(`已禁用 ${target.name}`);
				}}
			/>
		</>
	);
}

function RoleTags({ member }: { member: MemberSummary }) {
	return (
		<div className="flex flex-wrap gap-1">
			{member.role_tags.map((tag) => (
				<Badge key={tag} variant="secondary">
					{tag}
				</Badge>
			))}
		</div>
	);
}

function StatusBadges({ member }: { member: MemberSummary }) {
	return (
		<div className="flex flex-wrap items-center gap-1">
			{memberBadges(member).map((badge) => (
				<Badge key={badge.text} title={badge.title} className={STATUS_TONE_CLASS[badge.tone]}>
					{badge.text}
				</Badge>
			))}
		</div>
	);
}

function DisableButton({ member, onDisable }: { member: MemberSummary; onDisable: () => void }) {
	if (member.status === "disabled") return null;
	return (
		<Button variant="outline" size="sm" className="text-destructive" onClick={onDisable}>
			禁用
		</Button>
	);
}

function EnableButton({
	member,
	onEnable,
}: {
	member: MemberSummary;
	onEnable: (member: MemberSummary) => Promise<unknown>;
}) {
	const enable = useSubmit({ mutationFn: () => onEnable(member) });
	if (member.status !== "disabled") return null;
	return (
		<div className="flex flex-col items-end gap-1">
			<Button variant="outline" size="sm" disabled={enable.isPending} onClick={() => void enable.run(undefined)}>
				{enable.isPending ? "启用中…" : "启用"}
			</Button>
			{enable.errorMessage && <FieldErrorText>{enable.errorMessage}</FieldErrorText>}
		</div>
	);
}

function MemberInfoDialog({
	member,
	onClose,
	onEdit,
	onDisable,
	onEnable,
}: {
	member: MemberSummary | null;
	onClose: () => void;
	onEdit: (member: MemberSummary) => void;
	onDisable: (member: MemberSummary) => void;
	onEnable: (member: MemberSummary) => Promise<unknown>;
}) {
	return (
		<Dialog open={member !== null} onOpenChange={(open) => !open && onClose()}>
			<DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md">
				<DialogHeader>
					<DialogTitle>会员信息</DialogTitle>
				</DialogHeader>
				{member && (
					<>
						<dl className="flex flex-col gap-2">
							{memberInfoRows(member).map(([label, value]) => (
								<div key={label} className="flex justify-between gap-4 text-sm">
									<dt className="text-muted-foreground">{label}</dt>
									<dd className="text-right">{value}</dd>
								</div>
							))}
						</dl>
						<DialogFooter className="flex-wrap">
							<Button type="button" variant="outline" onClick={onClose}>
								关闭
							</Button>
							<Button type="button" onClick={() => onEdit(member)}>
								编辑
							</Button>
							<DisableButton member={member} onDisable={() => onDisable(member)} />
							<EnableButton member={member} onEnable={onEnable} />
						</DialogFooter>
					</>
				)}
			</DialogContent>
		</Dialog>
	);
}

const REVEAL_FIELDS = ["phone", "id_number", "ec_phone"] as const;
type RevealField = (typeof REVEAL_FIELDS)[number];

interface FormValues {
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

const EMPTY_VALUES: FormValues = {
	name: "",
	phone: "",
	id_type: "id_card",
	id_number: "",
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

function initialValues(member: MemberSummary | null): FormValues {
	if (!member) return { ...EMPTY_VALUES, roles: [...EMPTY_VALUES.roles] };
	return {
		name: member.name,
		phone: "",
		id_type: member.id_type,
		id_number: "",
		nickname: member.nickname === member.name ? "" : member.nickname,
		gender: member.gender ?? "",
		avatar_url: member.avatar_url ?? "",
		roles: rolesFromBits(member.role_bits),
		password: "",
		ec_name: member.ec_name ?? "",
		ec_relation: member.ec_relation ?? "",
		ec_phone: "",
		clear_ec: false,
		membership_start: member.membership_start,
		membership_end: member.membership_end,
	};
}
interface FieldCtx {
	values: FormValues;
	errors: Record<string, string>;
	member: MemberSummary | null;
	set: <K extends keyof FormValues>(key: K, value: FormValues[K]) => void;
	reveal: (key: RevealField, value: string) => void;
}

function MemberFormDialog({
	open,
	onOpenChange,
	member,
	onSaved,
}: {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	member: MemberSummary | null;
	onSaved: (message: string) => void;
}) {
	const queryClient = useQueryClient();
	const mode = member ? "edit" : "create";
	const detail = useQuery({ ...memberDetailQuery(member?.id ?? 0), enabled: member !== null });
	const [values, setValues] = useState<FormValues>(() => initialValues(member));
	const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
	const touched = useRef(new Set<RevealField>());

	// 明文只来自详情接口；管理员在载入完成前已经输入过的字段不覆盖
	useEffect(() => {
		if (!detail.data) return;
		const reveal: Record<RevealField, string> = {
			phone: detail.data.phone,
			id_number: detail.data.id_number ?? "",
			ec_phone: detail.data.ec_phone ?? "",
		};
		setValues((prev) => {
			const next = { ...prev };
			for (const field of REVEAL_FIELDS) {
				if (!touched.current.has(field)) next[field] = reveal[field];
			}
			return next;
		});
	}, [detail.data]);

	const ready = mode === "create" || detail.data !== undefined;

	const submit = useSubmit({
		mutationFn: async (parsed: MemberFormParsed) => {
			if (member) {
				await api.PUT("/api/admin/members/{member_id}", {
					params: { path: { member_id: member.id } },
					body: toUpdateBody(parsed),
				});
			} else {
				await api.POST("/api/admin/members", { body: toCreateBody(parsed) });
			}
		},
		onSuccess: async (_, parsed) => {
			await invalidateMembers(queryClient);
			onSaved(member ? `已保存 ${parsed.name}` : `已新增 ${parsed.name}`);
			if (!member) {
				setValues({ ...EMPTY_VALUES, roles: [...EMPTY_VALUES.roles] });
				touched.current.clear();
			}
		},
	});

	function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		const parsed = memberFormSchema({
			mode,
			defaultPassword: member?.default_password ?? false,
			hasEmergencyContact: member?.has_emergency_contact ?? false,
		}).safeParse(values);
		if (!parsed.success) {
			setFieldErrors(collectFieldErrors(parsed.error));
			const first = parsed.error.issues[0]?.path[0];
			if (first) document.getElementById(`member-${String(first)}`)?.scrollIntoView({ block: "nearest" });
			return;
		}
		setFieldErrors({});
		void submit.run(parsed.data);
	}

	function set<K extends keyof FormValues>(key: K, value: FormValues[K]) {
		setValues((prev) => ({ ...prev, [key]: value }));
	}

	function reveal(key: RevealField, value: string) {
		touched.current.add(key);
		set(key, value);
	}

	function changeOpen(next: boolean) {
		if (submit.isPending) return;
		if (!next) {
			submit.reset();
			setFieldErrors({});
		}
		onOpenChange(next);
	}

	const ctx: FieldCtx = { values, errors: fieldErrors, member, set, reveal };

	return (
		<Dialog open={open} onOpenChange={changeOpen}>
			<DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-2xl">
				<DialogHeader>
					<DialogTitle>{member ? `编辑成员：${member.name}` : "新增成员"}</DialogTitle>
					{!member && (
						<DialogDescription>
							建立成员档案；手机号用于登录小程序，带教练或管理权限的账号必须设置登录密码。
						</DialogDescription>
					)}
				</DialogHeader>
				<form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
					{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
					{member?.default_password && (
						<Alert variant="destructive">
							<AlertDescription>{DEFAULT_PASSWORD_WARNING}</AlertDescription>
						</Alert>
					)}
					{mode === "edit" && detail.isPending && (
						<p className="text-muted-foreground text-sm">正在载入完整的手机号、证件号与紧急联系电话…</p>
					)}
					{mode === "edit" && detail.error && <LoadError error={detail.error} onRetry={() => void detail.refetch()} />}

					<div className="grid grid-cols-1 gap-4 md:grid-cols-2">
						<BasicFields ctx={ctx} />
						<RoleFields ctx={ctx} mode={mode} />
						<ContactFields ctx={ctx} />
						<MembershipFields ctx={ctx} />
					</div>

					<DialogFooter>
						<Button type="button" variant="outline" onClick={() => changeOpen(false)} disabled={submit.isPending}>
							取消
						</Button>
						<Button type="submit" disabled={submit.isPending || !ready}>
							{submit.isPending ? "保存中…" : member ? "确认保存" : "确认新增"}
						</Button>
					</DialogFooter>
				</form>
			</DialogContent>
		</Dialog>
	);
}

function SectionTitle({ children }: { children: ReactNode }) {
	return <h3 className="text-muted-foreground text-sm font-medium md:col-span-2">{children}</h3>;
}

function Field({
	id,
	label,
	error,
	hint,
	className,
	children,
}: {
	id: string;
	label: string;
	error?: string;
	hint?: string;
	className?: string;
	children: ReactNode;
}) {
	return (
		<div className={cn("space-y-2", className)}>
			<Label htmlFor={id}>{label}</Label>
			{children}
			{hint && <p className="text-muted-foreground text-xs">{hint}</p>}
			{error && <FieldErrorText>{error}</FieldErrorText>}
		</div>
	);
}

/** 可带「未填」的下拉：空值用 NONE 占位，表单里仍存空字符串。 */
function ChoiceSelect({
	id,
	value,
	options,
	onChange,
}: {
	id: string;
	value: string;
	options: { value: string; label: string }[];
	onChange: (value: string) => void;
}) {
	const all = options.some((o) => o.value === NONE) ? options : [{ value: NONE, label: "未填" }, ...options];
	const current = value || NONE;
	return (
		<Select
			items={Object.fromEntries(all.map((o) => [o.value, o.label]))}
			value={current}
			onValueChange={(v) => onChange(v === NONE ? "" : String(v))}
		>
			<SelectTrigger id={id} className="w-full">
				<SelectValue />
			</SelectTrigger>
			<SelectContent>
				{all.map((o) => (
					<SelectItem key={o.value} value={o.value}>
						{o.label}
					</SelectItem>
				))}
			</SelectContent>
		</Select>
	);
}

function BasicFields({ ctx }: { ctx: FieldCtx }) {
	const { values, errors, member, set, reveal } = ctx;
	return (
		<>
			<SectionTitle>基本信息</SectionTitle>
			<Field id="member-name" label="姓名 *" error={errors.name}>
				<Input
					id="member-name"
					value={values.name}
					maxLength={MEMBER_NAME_MAX}
					onChange={(e) => set("name", e.target.value)}
					aria-invalid={errors.name !== undefined}
				/>
			</Field>
			<Field id="member-phone" label={member ? "手机号（留空不修改）" : "手机号 *"} error={errors.phone}>
				<Input
					id="member-phone"
					value={values.phone}
					maxLength={PHONE_MAX}
					placeholder={member ? member.phone_masked : ""}
					autoComplete="off"
					onChange={(e) => reveal("phone", e.target.value)}
					aria-invalid={errors.phone !== undefined}
				/>
			</Field>
			<Field id="member-id_type" label="证件类型" error={errors.id_type}>
				<ChoiceSelect
					id="member-id_type"
					value={values.id_type}
					options={ID_TYPE_OPTIONS}
					onChange={(v) => set("id_type", v)}
				/>
			</Field>
			<Field id="member-id_number" label={member ? "证件号（留空不修改）" : "证件号 *"} error={errors.id_number}>
				<Input
					id="member-id_number"
					value={values.id_number}
					maxLength={64}
					placeholder={member ? (member.id_number_masked ?? "") : ""}
					autoComplete="off"
					onChange={(e) => reveal("id_number", e.target.value)}
					aria-invalid={errors.id_number !== undefined}
				/>
			</Field>
			<Field id="member-nickname" label="昵称（默认同姓名）" error={errors.nickname}>
				<Input
					id="member-nickname"
					value={values.nickname}
					maxLength={64}
					onChange={(e) => set("nickname", e.target.value)}
				/>
			</Field>
			<Field id="member-gender" label="性别" error={errors.gender}>
				<ChoiceSelect
					id="member-gender"
					value={values.gender}
					options={GENDER_OPTIONS}
					onChange={(v) => set("gender", v)}
				/>
			</Field>
			<Field id="member-avatar_url" label="头像链接" error={errors.avatar_url} className="md:col-span-2">
				<Input
					id="member-avatar_url"
					value={values.avatar_url}
					maxLength={AVATAR_URL_MAX}
					onChange={(e) => set("avatar_url", e.target.value)}
				/>
			</Field>
		</>
	);
}

function RoleFields({ ctx, mode }: { ctx: FieldCtx; mode: MemberFormMode }) {
	const { values, errors, set } = ctx;
	return (
		<>
			<SectionTitle>权限（位掩码：会员 1 / 教练 2 / 管理 4 / 散客 8）</SectionTitle>
			<div className="flex flex-wrap gap-4 md:col-span-2">
				{ROLE_FLAGS.map((flag) => (
					<Label key={flag.bit} className="flex items-center gap-2 text-sm font-normal">
						<Checkbox
							id={`member-role-${flag.bit}`}
							checked={values.roles.includes(flag.bit)}
							onCheckedChange={(checked) =>
								set(
									"roles",
									checked === true ? [...values.roles, flag.bit] : values.roles.filter((b) => b !== flag.bit),
								)
							}
						/>
						{flag.label}
					</Label>
				))}
			</div>
			<Field id="member-password" label="登录密码（留空不修改）" error={errors.password} hint={passwordHint(mode)}>
				<Input
					id="member-password"
					type="password"
					autoComplete="new-password"
					value={values.password}
					maxLength={64}
					onChange={(e) => set("password", e.target.value)}
					aria-invalid={errors.password !== undefined}
				/>
			</Field>
		</>
	);
}

function ContactFields({ ctx }: { ctx: FieldCtx }) {
	const { values, errors, member, set, reveal } = ctx;
	return (
		<>
			<SectionTitle>安全与联络（紧急联系人为下水安全兜底信息）</SectionTitle>
			<Field id="member-ec_name" label="紧急联系人" error={errors.ec_name}>
				<Input
					id="member-ec_name"
					value={values.ec_name}
					maxLength={EC_NAME_MAX}
					onChange={(e) => set("ec_name", e.target.value)}
				/>
			</Field>
			<Field id="member-ec_relation" label="关系" error={errors.ec_relation}>
				<ChoiceSelect
					id="member-ec_relation"
					value={values.ec_relation}
					options={EC_RELATION_OPTIONS.map((o) => ({ value: o, label: o }))}
					onChange={(v) => set("ec_relation", v)}
				/>
			</Field>
			<Field
				id="member-ec_phone"
				label={member ? "紧急联系电话（留空不修改）" : "紧急联系电话"}
				error={errors.ec_phone}
			>
				<Input
					id="member-ec_phone"
					value={values.ec_phone}
					maxLength={PHONE_MAX}
					placeholder={member ? member.ec_phone_masked : ""}
					autoComplete="off"
					onChange={(e) => reveal("ec_phone", e.target.value)}
					aria-invalid={errors.ec_phone !== undefined}
				/>
			</Field>
			{member && member.has_emergency_contact && (
				<Label className="flex items-center gap-2 text-sm font-normal md:col-span-2">
					<Checkbox
						id="member-clear_ec"
						checked={values.clear_ec}
						onCheckedChange={(checked) => set("clear_ec", checked === true)}
					/>
					清除紧急联系人
				</Label>
			)}
		</>
	);
}

function MembershipFields({ ctx }: { ctx: FieldCtx }) {
	const { values, errors, set } = ctx;
	return (
		<>
			<SectionTitle>会员有效期（闭区间；散客 / 教练可不限）</SectionTitle>
			<Field id="member-membership_start" label="生效起始日" error={errors.membership_start}>
				<Input
					id="member-membership_start"
					type="date"
					value={values.membership_start}
					onChange={(e) => set("membership_start", e.target.value)}
				/>
			</Field>
			<Field id="member-membership_end" label="生效结束日" error={errors.membership_end}>
				<Input
					id="member-membership_end"
					type="date"
					value={values.membership_end}
					onChange={(e) => set("membership_end", e.target.value)}
				/>
			</Field>
		</>
	);
}
