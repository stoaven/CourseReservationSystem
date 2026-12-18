import { Info } from "lucide-react";
import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

interface PageHeaderProps {
	title: string;
	subtitle: string;
	infoContent?: ReactNode;
	children?: ReactNode;
}

/** Title + subtitle block. No filter state, no data fetching — callers
 *  compose the filter section and content as children. */
export function PageHeader({ title, subtitle, infoContent, children }: PageHeaderProps) {
	return (
		<div className="space-y-0">
			<div className="mb-4">
				<h1 className="flex items-center gap-2 text-3xl font-bold">
					{title}
					{infoContent && (
						<Tooltip>
							<TooltipTrigger render={<Info className="text-muted-foreground h-5 w-5 cursor-help" />} />
							<TooltipContent className="max-w-xs text-sm font-normal">{infoContent}</TooltipContent>
						</Tooltip>
					)}
				</h1>
				<p className="text-muted-foreground mt-1">{subtitle}</p>
			</div>
			{children}
		</div>
	);
}

/** Wrapper for the filter bar + visibility bar sitting under the page title. */
export function FilterSection({ children }: { children: ReactNode }) {
	return <div className="pt-2 pb-4">{children}</div>;
}

/** Second-level heading inside a page; `children` sits on the right (toggles, buttons). */
export function SectionHeading({ title, children }: { title: string; children?: ReactNode }) {
	return (
		<div className="mb-3 flex flex-wrap items-center justify-between gap-2">
			<h2 className="text-xl font-semibold">{title}</h2>
			{children}
		</div>
	);
}
