import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Card, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";

export function ForbiddenPage() {
	return (
		<div className="bg-muted/30 flex min-h-screen items-center justify-center p-4">
			<Card className="w-md">
				<CardHeader className="text-center">
					<CardTitle className="text-xl">没有权限</CardTitle>
					<p className="text-muted-foreground text-sm">当前账号不能执行这个操作，如需开通请联系其他管理员。</p>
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
