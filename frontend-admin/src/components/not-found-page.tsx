import { Link } from "@tanstack/react-router";

export function NotFoundPage() {
	return (
		<main className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
			<h1 className="text-2xl font-semibold">页面不存在</h1>
			<Link to="/" className="text-primary underline underline-offset-4">
				回首页
			</Link>
		</main>
	);
}
