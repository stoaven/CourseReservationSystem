import type { ErrorComponentProps } from "@tanstack/react-router";
import { useRouter } from "@tanstack/react-router";
import { LoadError, PageSkeleton } from "@/components/feedback";

export function DefaultErrorComponent({ error, reset }: ErrorComponentProps) {
	const router = useRouter();
	const retry = () => {
		reset?.();
		void router.invalidate();
	};
	return (
		<main className="p-6">
			<LoadError error={error} onRetry={retry} />
		</main>
	);
}

export function DefaultPendingComponent() {
	return (
		<main className="p-6">
			<PageSkeleton />
		</main>
	);
}
