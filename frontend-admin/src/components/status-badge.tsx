import { Badge } from "@/components/ui/badge";
import { STATUS_TONE_CLASS, statusTone } from "@/lib/status";
import { cn } from "@/lib/utils";

export function StatusBadge({ statusText, className }: { statusText: string; className?: string }) {
	return <Badge className={cn(STATUS_TONE_CLASS[statusTone(statusText)], className)}>{statusText}</Badge>;
}
