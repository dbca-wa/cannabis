import { useState } from "react";
import { History } from "lucide-react";
import {
	Tooltip,
	TooltipContent,
	TooltipTrigger,
} from "@/shared/components/ui/tooltip";
import { useCaseLegacySource } from "../hooks/useCaseLegacySource";

// Columns worth reading at a glance; the case itself shows every column.
const SUMMARY_COLUMNS = [
	"Certification Date",
	"Defendant",
	"Police Officer",
	"Tag Number",
	"Description",
	"Result",
	"Other Matters",
];
const COLUMN_LABELS: Record<string, string> = {
	Result: "Result (Section B)",
	"Other Matters": "Other Matters (Section C)",
};
const MAX_ROWS = 3;

/** Access stores dates with a midnight time; the time adds nothing. */
const displayValue = (value: string): string =>
	value.replace(/^(\d{4}-\d{2}-\d{2})[ T]00:00:00$/, "$1");

interface LegacySourceTooltipProps {
	caseId: number;
	caseNumber: string;
}

/**
 * An icon beside an imported case that shows, on hover or focus, the old
 * system rows the case was made from. The rows load when it first opens.
 */
export const LegacySourceTooltip = ({
	caseId,
	caseNumber,
}: LegacySourceTooltipProps) => {
	const [open, setOpen] = useState(false);
	const [requested, setRequested] = useState(false);
	const { data, isLoading, isError } = useCaseLegacySource(caseId, requested);

	const handleOpenChange = (next: boolean) => {
		setOpen(next);
		if (next) setRequested(true);
	};

	const rows = data ?? [];
	const shown = rows.slice(0, MAX_ROWS);

	return (
		<Tooltip open={open} onOpenChange={handleOpenChange} delayDuration={250}>
			<TooltipTrigger asChild>
				<button
					type="button"
					onClick={(e) => {
						e.stopPropagation();
						handleOpenChange(!open);
					}}
					className="inline-flex items-center justify-center size-6 rounded text-muted-foreground hover:text-foreground hover:bg-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 cursor-pointer"
					aria-label={`Show the old system record for case ${caseNumber}`}
				>
					<History className="size-3.5" aria-hidden="true" />
				</button>
			</TooltipTrigger>
			<TooltipContent
				side="right"
				align="start"
				collisionPadding={12}
				className="max-w-md p-0 text-left text-pretty select-text"
			>
				<div className="max-h-[min(32rem,calc(var(--radix-tooltip-content-available-height)-1rem))] overflow-y-auto px-4 py-3 space-y-3">
					{isLoading || (!data && !isError) ? (
						<p>Loading the old system record…</p>
					) : isError ? (
						<p>The old system record could not be loaded.</p>
					) : rows.length === 0 ? (
						<p>No old system record is stored for this case.</p>
					) : (
						<>
							{shown.map((row) => {
								const columns = SUMMARY_COLUMNS.map((label) =>
									row.columns.find((c) => c.label === label)
								).filter((c): c is NonNullable<typeof c> => !!c);
								return (
									<div key={row.id} className="space-y-1">
										<p className="font-semibold text-[13px]">
											Old certificate {row.certificate_number}
										</p>
										<dl className="space-y-1">
											{columns.map((column) => (
												<div key={column.label}>
													<dt className="text-[11px] uppercase tracking-wide text-slate-300">
														{COLUMN_LABELS[column.label] ?? column.label}
													</dt>
													<dd className="line-clamp-3 whitespace-pre-line break-words">
														{displayValue(column.value)}
													</dd>
												</div>
											))}
										</dl>
									</div>
								);
							})}
							{rows.length > MAX_ROWS && (
								<p className="text-slate-300">
									And {rows.length - MAX_ROWS} more old certificate
									{rows.length - MAX_ROWS === 1 ? "" : "s"}. Open the case to
									read them all.
								</p>
							)}
						</>
					)}
				</div>
			</TooltipContent>
		</Tooltip>
	);
};
