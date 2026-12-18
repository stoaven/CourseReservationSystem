import { createFileRoute, redirect, useNavigate } from "@tanstack/react-router";
import { Waves } from "lucide-react";
import type { FormEvent } from "react";
import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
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
		<div className="bg-muted/30 flex min-h-screen items-center justify-center p-4">
			<div className="mx-auto w-md">
				<div className="flex items-center justify-center gap-3">
					<div className="bg-primary text-primary-foreground flex size-10 items-center justify-center rounded-xl">
						<Waves className="size-5" />
					</div>
					<div className="leading-tight">
						<div className="text-lg font-semibold">赛艇俱乐部</div>
						<div className="text-muted-foreground text-sm">管理后台</div>
					</div>
				</div>
				<Card className="my-8">
					<CardHeader className="text-center">
						<CardTitle className="text-xl">登录</CardTitle>
					</CardHeader>
					<Separator />
					<CardContent>
						<form onSubmit={onSubmit} className="w-full space-y-4">
							{login.isError && (
								<Alert variant="destructive">
									<AlertDescription>{errorMessage(login.error)}</AlertDescription>
								</Alert>
							)}
							<div className="space-y-2">
								<Label htmlFor="phone">手机号</Label>
								<Input
									id="phone"
									type="tel"
									inputMode="numeric"
									autoComplete="username"
									value={phone}
									onChange={(e) => setPhone(e.target.value)}
									required
								/>
							</div>
							<div className="space-y-2">
								<Label htmlFor="password">密码</Label>
								<Input
									id="password"
									type="password"
									autoComplete="current-password"
									value={password}
									onChange={(e) => setPassword(e.target.value)}
									required
								/>
							</div>
							<Button type="submit" className="w-full" disabled={login.isPending}>
								{login.isPending ? "登录中…" : "登录"}
							</Button>
						</form>
					</CardContent>
					<CardFooter className="justify-center">
						<p className="text-muted-foreground text-sm text-center">
							仅带「管理」权限的账号可登录管理后台。账号在「成员管理」里新增，登录密码在该成员的「编辑」弹窗里设置。
						</p>
					</CardFooter>
				</Card>
			</div>
		</div>
	);
}
