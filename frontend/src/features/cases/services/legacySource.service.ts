import { apiClient } from "@/shared/services/api";
import { ENDPOINTS } from "@/shared/services/api/endpoints";
import type { LegacySourceRecord } from "../types/legacySource.types";

/** The old system rows an imported case was made from. */
export const getCaseLegacySource = async (
	caseId: number
): Promise<LegacySourceRecord[]> => {
	return apiClient.get<LegacySourceRecord[]>(
		ENDPOINTS.CASES.LEGACY_SOURCE(caseId)
	);
};
