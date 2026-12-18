import { Link } from "@tanstack/react-router";

export function ForbiddenPage() {
	return (
		<main className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
			<h1 className="text-2xl font-semibold">没有权限</h1>
			<p className="text-muted-foreground">当前账号不能执行这个操作，如需开通请联系其他管理员。</p>
			<Link to="/" className="text-primary underline underline-offset-4">
				回首页
			</Link>
		</main>
	);
}
