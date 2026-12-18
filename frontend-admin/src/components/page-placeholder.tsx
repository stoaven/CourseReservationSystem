import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";

export function PagePlaceholder({ title }: { title: string }) {
	return (
		<PageHeader title={title} subtitle="页面建设中">
			<Card>
				<CardContent className="text-muted-foreground">页面建设中</CardContent>
			</Card>
		</PageHeader>
	);
}
