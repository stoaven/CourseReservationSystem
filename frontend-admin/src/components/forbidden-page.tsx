import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { api } from "@/lib/api";
import { goToLogin, HOME_PATH } from "@/lib/auth";

/** 403 时登录态还在：先清掉 Cookie 再去登录页，否则登录页会把人弹回首页继续 403。 */
export function ForbiddenPage() {
	const queryClient = useQueryClient();

	async function relogin() {
		try {
			await api.POST("/api/admin/logout");
		} catch {
			// Cookie 可能已失效，清不掉也照样去登录页
		}
		queryClient.clear();
		goToLogin(HOME_PATH);
	}

	return (
		<div className="bg-muted/30 flex min-h-screen items-center justify-center p-4">
			<Card className="w-md">
				<CardHeader className="text-center">
					<CardTitle className="text-xl">没有权限</CardTitle>
					<p className="text-muted-foreground text-sm">当前账号没有管理后台权限，如需开通请联系其他管理员。</p>
				</CardHeader>
				<Separator />
				<CardFooter className="justify-center">
					<Button variant="outline" onClick={() => void relogin()}>
						重新登录
					</Button>
				</CardFooter>
			</Card>
		</div>
	);
}
