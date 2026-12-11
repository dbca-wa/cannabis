import { useQuery } from "@tanstack/react-query";
import { retryUnlessClientError } from "@/shared/utils/query-retry.utils";
import { getCaseLegacySource } from "../services/legacySource.service";
import { casesQueryKeys } from "./useCases";

/**
 * The old system rows of an imported case. Fetched only when `enabled`, so a
 * list can load them on demand (for example when a tooltip opens).
 */
export const useCaseLegacySource = (caseId: number, enabled: boolean) => {
	return useQuery({
		queryKey: [...casesQueryKeys.detail(caseId), "legacy-source"],
		queryFn: () => getCaseLegacySource(caseId),
		enabled,
		// The imported rows never change.
		staleTime: 30 * 60_000,
		retry: retryUnlessClientError(2),
	});
};
