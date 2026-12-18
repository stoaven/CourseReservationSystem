import type { ErrorComponentProps } from "@tanstack/react-router";

export function DefaultErrorComponent({ error, reset }: ErrorComponentProps) {
	return (
		<main className="flex flex-col gap-3 p-6">
			<h1 className="text-2xl font-semibold">页面加载出错</h1>
			<p className="text-muted-foreground">{error instanceof Error ? error.message : String(error)}</p>
			{reset && (
				<button type="button" onClick={reset} className="w-fit text-primary underline underline-offset-4">
					重试
				</button>
			)}
		</main>
	);
}

export function DefaultPendingComponent() {
	return <p className="p-6 text-muted-foreground">加载中…</p>;
}
