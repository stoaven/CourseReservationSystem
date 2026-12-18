import { createFileRoute, redirect, useNavigate } from "@tanstack/react-router";
import type { FormEvent } from "react";
import { useState } from "react";
import { safeNext } from "@/lib/auth";
import { errorMessage, meQuery, useLogin } from "@/lib/session";

export const Route = createFileRoute("/login")({
	validateSearch: (search: Record<string, unknown>): { next?: string } => ({
		next: typeof search.next === "string" ? search.next : undefined,
	}),
	beforeLoad: async ({ context }) => {
		try {
			await context.queryClient.fetchQuery(meQuery);
		} catch {
			return;
		}
		throw redirect({ to: "/", replace: true });
	},
	component: LoginPage,
});

function LoginPage() {
	const { next } = Route.useSearch();
	const navigate = useNavigate();
	const login = useLogin();
	const [phone, setPhone] = useState("");
	const [password, setPassword] = useState("");

	async function onSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		await login
			.mutateAsync({ phone: phone.trim(), password })
			.then(() => navigate({ href: safeNext(next), replace: true }))
			.catch(() => undefined);
	}

	return (
		<main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-6 p-6">
			<h1 className="text-center text-2xl font-semibold">管理后台登录</h1>
			<form onSubmit={onSubmit} className="flex flex-col gap-4">
				<label className="flex flex-col gap-1">
					<span>手机号</span>
					<input
						type="tel"
						inputMode="numeric"
						autoComplete="username"
						value={phone}
						onChange={(e) => setPhone(e.target.value)}
						required
						className="rounded-md border px-3 py-2"
					/>
				</label>
				<label className="flex flex-col gap-1">
					<span>密码</span>
					<input
						type="password"
						autoComplete="current-password"
						value={password}
						onChange={(e) => setPassword(e.target.value)}
						required
						className="rounded-md border px-3 py-2"
					/>
				</label>
				{login.isError && <p className="text-destructive text-sm">{errorMessage(login.error)}</p>}
				<button type="submit" disabled={login.isPending} className="rounded-md bg-primary py-2 text-primary-foreground">
					{login.isPending ? "登录中…" : "登录"}
				</button>
			</form>
		</main>
	);
}
