export function PagePlaceholder({ title }: { title: string }) {
	return (
		<main className="p-6">
			<h1 className="text-2xl font-semibold">{title}</h1>
			<p className="text-muted-foreground">页面建设中</p>
		</main>
	);
}
