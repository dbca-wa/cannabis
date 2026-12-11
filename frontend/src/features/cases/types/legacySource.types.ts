/** One non-blank column of an old system (Access) certificate row. */
export interface LegacySourceColumn {
	label: string;
	value: string;
}

/** An old system certificate row that an imported case was made from. */
export interface LegacySourceRecord {
	id: number;
	certificate_number: string;
	columns: LegacySourceColumn[];
}
