import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Card, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";

export function NotFoundPage() {
	return (
		<div className="bg-muted/30 flex min-h-screen items-center justify-center p-4">
			<Card className="w-md">
				<CardHeader className="text-center">
					<CardTitle className="text-xl">页面不存在</CardTitle>
				</CardHeader>
				<Separator />
				<CardFooter className="justify-center">
					<Button variant="outline" nativeButton={false} render={<Link to="/" />}>
						回首页
					</Button>
				</CardFooter>
			</Card>
		</div>
	);
}
