import { Card } from "@/shared/components/ui/card";

export interface LegacySourceField {
	label: string;
	value: string;
}

interface LegacySourcePanelProps {
	fields: LegacySourceField[];
	needsReview: boolean;
}

/**
 * The old certificate's record from the Access database, exactly as stored, so
 * the result of each bag can be checked or set from what was certified.
 */
export const LegacySourcePanel = ({
	fields,
	needsReview,
}: LegacySourcePanelProps) => {
	if (fields.length === 0) return null;
	return (
		<Card
			className={`p-5 space-y-3 ${needsReview ? "border-amber-300 bg-amber-50/60 dark:border-amber-800 dark:bg-amber-950/20" : ""}`}
			aria-labelledby="legacy-source-heading"
		>
			<div className="space-y-1">
				<h3 id="legacy-source-heading" className="text-[15px] font-semibold">
					Old certificate record
				</h3>
				{needsReview ? (
					<p className="text-[13px] text-amber-800 dark:text-amber-300">
						The old certificate does not say clearly which result applies to
						each bag. Read the record below, then edit each bag marked{" "}
						<strong>Needs review</strong> and choose its result.
					</p>
				) : (
					<p className="text-[13px] text-muted-foreground">
						As recorded in the old system. The results below were taken from it.
					</p>
				)}
			</div>
			<dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-[minmax(10rem,auto)_1fr]">
				{fields.map((field) => (
					<div key={field.label} className="contents">
						<dt className="text-[13px] font-medium text-muted-foreground">
							{field.label === "Result"
								? "Result (Section B)"
								: field.label === "Other Matters"
									? "Other Matters (Section C)"
									: field.label}
						</dt>
						<dd className="text-[14px] whitespace-pre-wrap break-words">
							{field.value}
						</dd>
					</div>
				))}
			</dl>
		</Card>
	);
};
