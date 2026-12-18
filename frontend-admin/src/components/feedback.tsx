import { CircleCheckIcon, RefreshCwIcon } from "lucide-react";
import type { ReactNode, Ref } from "react";
import { useEffect } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
	AlertDialog,
	AlertDialogAction,
	AlertDialogCancel,
	AlertDialogContent,
	AlertDialogDescription,
	AlertDialogFooter,
	AlertDialogHeader,
	AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/session";
import { useSubmit } from "@/lib/submit";
import { cn } from "@/lib/utils";

export function SubmitError({ message, errorRef }: { message: string; errorRef?: Ref<HTMLDivElement> }) {
	return (
		<Alert ref={errorRef} variant="destructive">
			<AlertDescription>{message}</AlertDescription>
		</Alert>
	);
}

export function SuccessNotice({ children }: { children: ReactNode }) {
	return (
		<Alert>
			<CircleCheckIcon className="text-primary" />
			<AlertDescription>{children}</AlertDescription>
		</Alert>
	);
}

export function FieldErrorText({ children }: { children: ReactNode }) {
	return <p className="text-destructive text-sm">{children}</p>;
}

export function Field({
	id,
	label,
	error,
	hint,
	className,
	children,
}: {
	id: string;
	label: string;
	error?: string;
	hint?: string;
	className?: string;
	children: ReactNode;
}) {
	return (
		<div className={cn("space-y-2", className)}>
			<Label htmlFor={id}>{label}</Label>
			{children}
			{hint && <p className="text-muted-foreground text-xs">{hint}</p>}
			{error && <FieldErrorText>{error}</FieldErrorText>}
		</div>
	);
}

const SKELETON_ROWS = ["a", "b", "c", "d", "e", "f"];

export function PageSkeleton() {
	return (
		<Card className="gap-4">
			<CardHeader>
				<Skeleton className="h-5 w-40" />
			</CardHeader>
			<CardContent className="flex flex-col gap-3">
				{SKELETON_ROWS.map((row) => (
					<Skeleton key={row} className="h-9 w-full" />
				))}
			</CardContent>
		</Card>
	);
}

export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
	return (
		<Card className="gap-4">
			<CardHeader>
				<CardTitle className="text-base">加载失败</CardTitle>
				<CardDescription>{errorMessage(error)}</CardDescription>
			</CardHeader>
			<CardContent>
				<Button variant="outline" onClick={onRetry}>
					<RefreshCwIcon />
					重试
				</Button>
			</CardContent>
		</Card>
	);
}

export interface ConfirmDialogProps {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	title: string;
	description?: ReactNode;
	confirmText?: string;
	/** 抛错即视为失败：弹窗保持打开并显示错误；正常返回则关闭弹窗。 */
	onConfirm: () => Promise<unknown>;
}

export function ConfirmDialog({
	open,
	onOpenChange,
	title,
	description,
	confirmText = "确认",
	onConfirm,
}: ConfirmDialogProps) {
	const submit = useSubmit({ mutationFn: () => onConfirm(), onSuccess: () => onOpenChange(false) });
	const { reset } = submit;

	useEffect(() => {
		if (!open) reset();
	}, [open, reset]);

	return (
		<AlertDialog
			open={open}
			onOpenChange={(next) => {
				if (!submit.isPending) onOpenChange(next);
			}}
		>
			<AlertDialogContent>
				<AlertDialogHeader>
					<AlertDialogTitle>{title}</AlertDialogTitle>
					{description && <AlertDialogDescription>{description}</AlertDialogDescription>}
				</AlertDialogHeader>
				{submit.errorMessage && <SubmitError message={submit.errorMessage} errorRef={submit.errorRef} />}
				<AlertDialogFooter>
					<AlertDialogCancel disabled={submit.isPending}>取消</AlertDialogCancel>
					<AlertDialogAction
						variant="destructive"
						disabled={submit.isPending}
						onClick={() => void submit.run(undefined)}
					>
						{submit.isPending ? "处理中…" : confirmText}
					</AlertDialogAction>
				</AlertDialogFooter>
			</AlertDialogContent>
		</AlertDialog>
	);
}
