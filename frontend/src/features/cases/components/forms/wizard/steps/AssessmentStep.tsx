import { useState, useEffect, useRef } from "react";
import { observer } from "mobx-react-lite";
import { Package, Plus, Layers, Save, Trash2, Loader2 } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { invalidateRelatedQueries } from "@/shared/services/cache/queryInvalidation";
import {
	getErrorMessage,
	isAxiosErrorResponse,
} from "@/shared/utils/error.utils";

import { Button } from "@/shared/components/ui/button";
import { Input } from "@/shared/components/ui/input";
import { Label } from "@/shared/components/ui/label";
import { Textarea } from "@/shared/components/ui/textarea";
import { cn } from "@/shared/utils/style.utils";
import { useDrugBagWranglerStore } from "@/app/providers/store.provider";
import type { BagValidationError } from "@/app/stores/derived/drug-bag-wrangler.store";
import { SectionCard } from "../SectionCard";
import { BagCard } from "../BagCard";
import { LegacySourcePanel, type LegacySourceField } from "./LegacySourcePanel";
import { BulkAddBagsModal } from "../BulkAddBagsModal";
import { useDrugBags } from "../../../../hooks/useDrugBags";
import { TemplatePicker } from "../../../templates/TemplatePicker";
import {
	femalePlantLine,
	sectionBText,
	smeLine,
	summariseResults,
} from "../../../../utils/certificateWording";
import { addBagsToForm } from "../../../../services/forms.service";
import {
	createAssessment,
	updateAssessment,
} from "../../../../services/assessments.service";
import type {
	DrugBag,
	DrugBagContentType,
	DrugBagUpdateRequest,
	BotanicalDetermination,
} from "../../../../types/drugBags.types";
import type { Priority3Form } from "@/shared/types/backend-api.types";
import { useSectionCTemplatesEnabled } from "@/shared/hooks/data/useFeatureFlags";

interface AssessmentStepProps {
	/** Case data from TanStack Query — contains bags array and text fields */
	caseData: Record<string, unknown> | null;
	/** Case ID for mutations */
	caseId: number;
	/** Whether the step has been touched (controls validation error display) */
	isTouched: boolean;
	/** Callback to persist field changes via mutation */
	onFieldChange: (field: string, value: unknown) => void;
	/** Callback to add a new Priority 3 form when none exists */
	onAddForm?: () => void;
}

const MAX_BAGS = 5;

interface BatchCreateBag {
	seal_tag_numbers: string;
	new_seal_tag_numbers: string | null;
	content_type: DrugBagContentType;
	determination: BotanicalDetermination;
	contains_female_plants?: boolean;
}

interface BatchCreatePayload {
	bags: BatchCreateBag[];
}

/**
 * Build the placeholder a submitted bag is shown as until the server responds.
 *
 * Ids are negative so they cannot collide with a real record, and are only ever
 * used as React keys — the list is replaced by server data once the request
 * settles.
 */
const buildProvisionalBag = (
	bag: BatchCreateBag,
	caseId: number,
	index: number
): DrugBag => {
	const now = new Date().toISOString();
	return {
		id: -(Date.now() + index),
		case: caseId,
		content_type: bag.content_type,
		content_type_display: bag.content_type,
		seal_tag_numbers: bag.seal_tag_numbers,
		new_seal_tag_numbers: bag.new_seal_tag_numbers,
		property_reference: null,
		gross_weight: null,
		net_weight: null,
		contains_female_plants: bag.contains_female_plants ?? false,
		security_movement_envelope: "",
		assessment: {
			id: -(Date.now() + index),
			determination: bag.determination,
			determination_display: bag.determination,
			is_cannabis: bag.determination.startsWith("cannabis"),
			assessment_date: now,
			botanist_notes: null,
			created_at: now,
			updated_at: now,
		},
		created_at: now,
		updated_at: now,
	};
};

/**
 * Map a backend batch-create error of the shape
 * `{ bags: [{ seal_tag_numbers: ["..."], ... }, ...] }` to per-bag validation
 * errors, aligned by index with the bags that were submitted, so the matching
 * unsaved bag sections get highlighted.
 */
const mapBatchErrorsToBags = (
	error: unknown,
	bags: { tempId: string }[]
): BagValidationError[] => {
	if (!isAxiosErrorResponse(error)) return [];
	const data = error.response?.data as { bags?: unknown } | undefined;
	const bagErrors = data?.bags;
	if (!Array.isArray(bagErrors)) return [];

	const mapped: BagValidationError[] = [];
	bagErrors.forEach((entry, index) => {
		const bag = bags[index];
		if (!bag || !entry || typeof entry !== "object") return;
		for (const [field, messages] of Object.entries(
			entry as Record<string, unknown>
		)) {
			const list = Array.isArray(messages) ? messages : [messages];
			for (const message of list) {
				mapped.push({ tempId: bag.tempId, field, message: String(message) });
			}
		}
	});
	return mapped;
};

/**
 * Assessment step — Approved Botanist selection, form-scoped drug bags (max
 * five per form producing one certificate) and the form's Section C notes.
 */
export const AssessmentStep = observer(function AssessmentStep({
	caseData,
	caseId,
	isTouched,
	onFieldChange,
	onAddForm,
}: AssessmentStepProps) {
	const [bulkModalOpen, setBulkModalOpen] = useState(false);
	const wrangler = useDrugBagWranglerStore();
	const queryClient = useQueryClient();

	const formId = caseData?.formId as number;
	// Forms imported from the old system: a bag with no result there shows that
	// plainly rather than as an outstanding determination.
	const isLegacy = !!caseData?.legacy_certificate_number;
	const legacySource = (caseData?.legacy_source ?? []) as LegacySourceField[];

	const { updateDrugBag, deleteDrugBag } = useDrugBags(caseId || null);

	// Form-scoped batch creation mutation.
	//
	// Applied optimistically: the saved list shows the new bags the moment the
	// request is accepted rather than waiting for the form to be refetched, so a
	// slow or cache-obstructed read cannot make a successful save look lost.
	const batchCreateMutation = useMutation({
		mutationFn: (data: BatchCreatePayload) => addBagsToForm(formId, data),
		onMutate: async (data: BatchCreatePayload) => {
			const formQueryKey = ["cases", "forms", formId];
			// Stop an in-flight read from overwriting the optimistic list.
			await queryClient.cancelQueries({ queryKey: formQueryKey });

			const previousForm =
				queryClient.getQueryData<Priority3Form>(formQueryKey);
			if (previousForm) {
				queryClient.setQueryData<Priority3Form>(formQueryKey, {
					...previousForm,
					bags: [
						...(previousForm.bags ?? []),
						...data.bags.map((bag, index) =>
							buildProvisionalBag(bag, caseId, index)
						),
					],
				});
			}

			return { previousForm, formQueryKey };
		},
		onError: (_error, _data, context) => {
			// Put the server's last known list back so the user does not see bags
			// that were rejected.
			if (context?.previousForm) {
				queryClient.setQueryData(context.formQueryKey, context.previousForm);
			}
		},
		onSuccess: () => {
			toast.success("Bags saved successfully");
		},
		onSettled: async () => {
			await queryClient.invalidateQueries({
				queryKey: ["cases", "forms", formId],
			});
			await invalidateRelatedQueries(queryClient, "drugBags");
		},
	});

	// Assessment mutations (inline — no dedicated hook)
	const createAssessmentMutation = useMutation({
		mutationFn: ({
			drugBagId,
			determination,
		}: {
			drugBagId: number;
			determination: BotanicalDetermination;
		}) => createAssessment(drugBagId, { determination }),
		onSuccess: async () => {
			await invalidateRelatedQueries(queryClient, "botanicalAssessments");
			toast.success("Drug bag created");
		},
		onError: () => {
			toast.error("Failed to create assessment");
		},
	});

	const updateAssessmentMutation = useMutation({
		mutationFn: ({
			assessmentId,
			determination,
		}: {
			assessmentId: number;
			determination: BotanicalDetermination;
		}) => updateAssessment(assessmentId, { determination }),
		onSuccess: async () => {
			await invalidateRelatedQueries(queryClient, "botanicalAssessments");
			toast.success("Assessment updated");
		},
		onError: () => {
			toast.error("Failed to update assessment");
		},
	});

	// Local state for textareas to avoid flicker during debounced PATCH
	// Highlights the notes field while it has focus, so the operator can see at a
	// glance where their typing will land on a long page.
	const [notesFocused, setNotesFocused] = useState(false);

	const serverNotes = (caseData?.additional_notes as string) ?? "";
	const templatesEnabled = useSectionCTemplatesEnabled();
	const [localNotes, setLocalNotes] = useState(serverNotes);
	// Re-seed the note from the server only when the active form changes. Seeding
	// on every server change let a debounced save's echo overwrite freshly typed
	// or template-applied text, which is what made switching templates need a few
	// tries before the old note was replaced.
	const notesFormIdRef = useRef(formId);
	useEffect(() => {
		if (notesFormIdRef.current !== formId) {
			notesFormIdRef.current = formId;
			setLocalNotes(serverNotes);
		}
	}, [formId, serverNotes]);

	// ALL hooks above this line — early return AFTER all hooks
	if (!formId) {
		return (
			<div className="flex flex-col items-center justify-center rounded-lg border border-dashed p-8 text-center">
				<Package className="mb-4 h-12 w-12 text-muted-foreground" />
				<p className="mb-2 text-sm font-medium">
					Add a Priority 3 form to begin recording drug bags.
				</p>
				<p className="mb-4 text-xs text-muted-foreground">
					Each form holds up to 5 drug bags and produces one certificate.
				</p>
				{onAddForm && (
					<Button type="button" onClick={onAddForm}>
						<Plus className="mr-2 h-4 w-4" />
						Add Priority 3 Form
					</Button>
				)}
			</div>
		);
	}

	// Derive data from caseData
	const serverBags: DrugBag[] = Array.isArray(caseData?.bags)
		? (caseData.bags as DrugBag[])
		: [];

	// What Section B and the automatic Section C lines will print, in the order
	// the certificate lists the bags. Null until every bag has a result.
	const orderedBags = [...serverBags].sort((a, b) => a.id - b.id);
	const certificateResults = summariseResults(
		orderedBags.map((b) => ({
			tag: b.seal_tag_numbers,
			determination: b.assessment?.determination,
		}))
	);
	const femaleLine = femalePlantLine(
		orderedBags.map((b) => ({
			tag: b.seal_tag_numbers,
			determination: b.assessment?.determination,
			female: b.contains_female_plants,
		}))
	);
	const envelopeLine = smeLine(
		caseData?.security_movement_envelope as string | null | undefined
	);
	// These print after the botanist's note, in the order the box lists
	// them: the bag result lines, the female plant sentence, then the
	// envelope sentence.
	const automaticLines = [
		...(certificateResults?.bagLines ?? []),
		...(femaleLine ? [femaleLine] : []),
		...(envelopeLine ? [envelopeLine] : []),
	];
	const resultsDiffer =
		!!certificateResults &&
		new Set(serverBags.map((b) => b.assessment?.determination)).size > 1;

	const totalBags = serverBags.length + wrangler.state.bags.length;
	const capReached = totalBags >= MAX_BAGS;

	// Matches the case-level assessment rule so this card can never report the
	// form's bags done while the page summary still asks for attention.
	const allServerBagsAssessed = serverBags.every(
		(bag) =>
			!!bag.assessment?.determination &&
			bag.assessment.determination !== "pending"
	);
	const bagsComplete =
		serverBags.length > 0 &&
		allServerBagsAssessed &&
		wrangler.state.bags.length === 0;

	const handleAddBag = () => wrangler.addBag();

	// Persist every prepared (in-memory) bag in one validated batch request.
	const handleConfirmAll = async () => {
		if (!formId) {
			toast.error("Cannot save bags — form not loaded yet");
			return;
		}
		const serverTags = serverBags.map((b) => b.seal_tag_numbers);
		if (!wrangler.validate(serverTags)) {
			const affected = wrangler.errorsForBag.size;
			toast.error(
				`${affected} bag${affected !== 1 ? "s" : ""} need attention — see the highlighted issues below each unsaved bag.`
			);
			return;
		}
		try {
			await batchCreateMutation.mutateAsync({
				bags: wrangler.state.bags.map((b) => ({
					seal_tag_numbers: b.seal_tag_numbers,
					new_seal_tag_numbers: b.new_seal_tag_numbers || null,
					content_type: b.content_type,
					determination: b.determination,
					contains_female_plants: b.contains_female_plants,
				})),
			});
			wrangler.clearBags(formId);
		} catch (error) {
			const message = getErrorMessage(error);

			// If the form is already at capacity, the bags almost certainly saved
			// on a previous attempt. Clear the unsaved copies and refresh so the
			// user sees the saved bags rather than being stuck re-submitting.
			if (message.includes("at most") || message.includes("already has")) {
				wrangler.clearBags(formId);
				await queryClient.invalidateQueries({
					queryKey: ["cases", "forms", formId],
				});
				toast.info(
					"These bags were already saved to the form. Refreshed the list."
				);
				return;
			}

			// Surface backend tag conflicts against the matching bag sections.
			const mapped = mapBatchErrorsToBags(error, wrangler.state.bags);
			if (mapped.length > 0) {
				wrangler.setValidationErrors(mapped);
				const affected = new Set(mapped.map((m) => m.tempId)).size;
				toast.error(
					`${affected} bag${affected !== 1 ? "s" : ""} rejected — see the highlighted issues below each unsaved bag.`
				);
			} else {
				toast.error(`Failed to save bags: ${message}`);
			}
		}
	};

	const handleBulkAdd = (
		bags: Array<{
			seal_tag_numbers: string;
			new_seal_tag_numbers: string;
			content_type: DrugBagContentType;
			determination: BotanicalDetermination;
			contains_female_plants: boolean;
		}>
	) => {
		const remaining = MAX_BAGS - serverBags.length - wrangler.state.bags.length;
		const capped = bags.slice(0, Math.max(0, remaining));
		if (capped.length < bags.length) {
			toast.info(
				`Only ${capped.length} of ${bags.length} bags added — this form holds at most ${MAX_BAGS} bags.`
			);
		}
		if (capped.length === 0) return;
		wrangler.addBags(
			capped.map((b) => ({
				seal_tag_numbers: b.seal_tag_numbers,
				new_seal_tag_numbers: b.new_seal_tag_numbers,
				content_type: b.content_type,
				determination: b.determination,
				contains_female_plants: b.contains_female_plants,
			}))
		);
	};

	const handleUpdateBag = async (bagId: number, data: DrugBagUpdateRequest) => {
		await updateDrugBag({ id: bagId, data });
	};
	const handleDeleteBag = async (bagId: number) => {
		await deleteDrugBag({ id: bagId, submissionId: caseId });
	};
	const handleCreateAssessment = (
		bagId: number,
		determination: BotanicalDetermination
	) => {
		createAssessmentMutation.mutate({ drugBagId: bagId, determination });
	};
	const handleUpdateAssessment = (
		assessmentId: number,
		determination: BotanicalDetermination
	) => {
		updateAssessmentMutation.mutate({ assessmentId, determination });
	};

	const handleInMemoryUpdate = (
		tempId: string,
		field: string,
		value: string | boolean
	) => {
		wrangler.updateBag(
			tempId,
			field as
				| "seal_tag_numbers"
				| "new_seal_tag_numbers"
				| "content_type"
				| "determination"
				| "contains_female_plants",
			value
		);
	};
	const handleInMemoryDelete = (tempId: string) => wrangler.removeBag(tempId);

	return (
		<div className="space-y-6">
			{/* Drug Bags Section */}
			<SectionCard
				title="Priority 3 Drug Bags"
				isComplete={bagsComplete}
				isInvalid={isTouched && serverBags.length === 0}
			>
				{serverBags.length === 0 && wrangler.state.bags.length === 0 ? (
					<div className="flex flex-col items-center justify-center rounded-lg border border-dashed p-8 text-center">
						<Package className="mb-4 h-12 w-12 text-muted-foreground" />
						<p className="mb-4 text-sm text-muted-foreground">
							No drug bags added yet. Add a bag to begin the assessment.
						</p>
					</div>
				) : (
					<div className="space-y-4">
						<p className="text-sm text-muted-foreground">
							This form holds up to {MAX_BAGS} drug bags. All bags produce a
							single certificate.
							{serverBags.length > 0 &&
								` ${serverBags.length} saved bag${serverBags.length !== 1 ? "s" : ""}`}
							{wrangler.state.bags.length > 0 &&
								`, ${wrangler.state.bags.length} unsaved`}
							.
						</p>

						{capReached && (
							<p className="text-sm font-medium text-amber-700 dark:text-amber-400">
								This form can hold at most {MAX_BAGS} bags. Add a new Priority 3
								Form to add more.
							</p>
						)}

						{/* Imported forms: the old certificate's own record, to check or
						    set each bag's result against */}
						{isLegacy && (
							<LegacySourcePanel
								fields={legacySource}
								needsReview={serverBags.some((bag) =>
									["mixed", "pending"].includes(
										bag.assessment?.determination ?? "pending"
									)
								)}
							/>
						)}

						{/* Saved bags — flat list */}
						{serverBags.length > 0 && (
							<div className="space-y-3">
								{serverBags.map((bag) => (
									<BagCard
										key={bag.id}
										bag={bag}
										onUpdateBag={handleUpdateBag}
										onCreateAssessment={handleCreateAssessment}
										onUpdateAssessment={handleUpdateAssessment}
										onDeleteBag={handleDeleteBag}
										isLegacy={isLegacy}
									/>
								))}
							</div>
						)}

						{/* Unsaved (in-memory) bags awaiting save */}
						{wrangler.state.bags.length > 0 && (
							<div className="space-y-3 rounded-xl border-2 border-dashed border-amber-300 p-4">
								<p className="text-sm font-medium text-amber-700 dark:text-amber-400">
									Unsaved bags — saved to this form once confirmed
								</p>
								{wrangler.state.bags.map((memBag) => {
									const bagErrors =
										wrangler.errorsForBag.get(memBag.tempId) ?? [];
									return (
										<div key={memBag.tempId} className="space-y-1">
											<BagCard
												bag={
													{
														id: memBag.tempId as unknown as number,
														case: caseId,
														content_type: memBag.content_type,
														content_type_display: memBag.content_type,
														seal_tag_numbers: memBag.seal_tag_numbers,
														new_seal_tag_numbers:
															memBag.new_seal_tag_numbers || null,
														property_reference: null,
														gross_weight: null,
														net_weight: null,
														contains_female_plants:
															memBag.contains_female_plants,
														security_movement_envelope: "",
														assessment:
															memBag.determination !== "pending"
																? {
																		id: 0,
																		determination: memBag.determination,
																		determination_display: memBag.determination,
																		is_cannabis: false,
																		assessment_date: null,
																		botanist_notes: null,
																		created_at: "",
																		updated_at: "",
																	}
																: null,
														created_at: "",
														updated_at: "",
													} satisfies DrugBag
												}
												onUpdateBag={(_id, data) => {
													const updates = data as Record<string, unknown>;
													for (const [key, val] of Object.entries(updates)) {
														handleInMemoryUpdate(
															memBag.tempId,
															key,
															typeof val === "boolean" ? val : String(val ?? "")
														);
													}
												}}
												onCreateAssessment={(_id, determination) =>
													handleInMemoryUpdate(
														memBag.tempId,
														"determination",
														determination
													)
												}
												onUpdateAssessment={(_id, determination) =>
													handleInMemoryUpdate(
														memBag.tempId,
														"determination",
														determination
													)
												}
												onDeleteBag={() => handleInMemoryDelete(memBag.tempId)}
												onConfirmUnsaved={async (data) => {
													if (!formId) {
														toast.error(
															"Cannot save bag — form not loaded yet"
														);
														return;
													}
													try {
														await batchCreateMutation.mutateAsync({
															bags: [
																{
																	seal_tag_numbers: data.seal_tag_numbers,
																	new_seal_tag_numbers:
																		data.new_seal_tag_numbers || null,
																	content_type: data.content_type,
																	determination: data.determination,
																	contains_female_plants:
																		data.contains_female_plants,
																},
															],
														});
														wrangler.removeBag(memBag.tempId);
													} catch {
														// Error toast handled by mutation
													}
												}}
												isUnsaved
												isSaving={batchCreateMutation.isPending}
											/>
											{bagErrors.length > 0 && (
												<ul className="ml-2 list-disc space-y-0.5 pl-4 text-xs text-red-600 dark:text-red-400">
													{bagErrors.map((err, i) => (
														<li key={i}>{err.message}</li>
													))}
												</ul>
											)}
										</div>
									);
								})}
							</div>
						)}
					</div>
				)}

				{/* Action buttons row */}
				<div className="mt-5 flex flex-wrap items-center gap-3 border-t border-border pt-5">
					<Button
						type="button"
						variant="outline"
						size="sm"
						onClick={handleAddBag}
						disabled={capReached}
					>
						<Plus className="mr-2 h-4 w-4" />
						Add Bag
					</Button>
					<Button
						type="button"
						variant="outline"
						size="sm"
						onClick={() => setBulkModalOpen(true)}
						disabled={capReached}
					>
						<Layers className="mr-2 h-4 w-4" />
						Add Multiple
					</Button>
					{wrangler.state.bags.length > 0 && (
						<Button
							type="button"
							variant="default"
							size="sm"
							onClick={handleConfirmAll}
							disabled={batchCreateMutation.isPending}
						>
							<Save className="mr-2 h-4 w-4" />
							{batchCreateMutation.isPending
								? "Saving..."
								: `Confirm All (${wrangler.state.bags.length})`}
						</Button>
					)}
					{wrangler.state.bags.length > 0 && (
						<Button
							type="button"
							variant="outline"
							size="sm"
							onClick={() => wrangler.clearBags(formId)}
							disabled={batchCreateMutation.isPending}
							className="ml-auto text-red-600 hover:text-red-700 dark:text-red-400 dark:hover:text-red-300"
						>
							<Trash2 className="mr-2 h-4 w-4" />
							Remove All Unsaved ({wrangler.state.bags.length})
						</Button>
					)}
				</div>
			</SectionCard>

			{/* Security Movement Envelope (per form) */}
			<SectionCard
				title="Security Movement Envelope"
				isComplete={
					((caseData?.security_movement_envelope as string) ?? "").trim()
						.length > 0
				}
				isInvalid={false}
				optional
				completionLabel="Security movement envelope recorded"
			>
				<div className="space-y-2">
					<Label htmlFor="security_movement_envelope">SME Number</Label>
					<Input
						id="security_movement_envelope"
						value={(caseData?.security_movement_envelope as string) ?? ""}
						onChange={(e) =>
							onFieldChange("security_movement_envelope", e.target.value)
						}
						placeholder="Enter security movement envelope number (optional)"
						aria-describedby="security-movement-envelope-hint"
					/>
					<p
						id="security-movement-envelope-hint"
						className="text-xs text-muted-foreground"
					>
						Optional. The security movement envelope number for this form. When
						set, Section C prints &quot;Subsamples placed into Security Movement
						Envelope&quot; followed by the number by itself.
					</p>
				</div>
			</SectionCard>

			{/* Section C Notes (other matters for the certificate) */}
			<SectionCard
				title="Section C Notes"
				isComplete={localNotes.trim().length > 0 || automaticLines.length > 0}
				isInvalid={false}
				optional
				completionLabel="Section C notes written"
			>
				<div className="space-y-4">
					{/* Templates are off unless switched on in the Django admin; Section C
					    fills itself, and the note below is always available. The picker
					    is keyed by form so its selection never carries over and
					    re-resolves onto another form's note. */}
					{templatesEnabled && (
						<TemplatePicker
							key={formId}
							caseData={caseData}
							bags={serverBags}
							currentValue={localNotes}
							onApply={(resolved) => {
								setLocalNotes(resolved);
								onFieldChange("additional_notes", resolved);
							}}
						/>
					)}
					{/* The per-bag result lines the certificate adds by itself, shown
					    so the botanist does not type them again. */}
					{resultsDiffer && certificateResults && (
						<p className="text-sm text-muted-foreground">
							The bags have different results, so Section B will read &quot;
							{sectionBText(certificateResults.sectionB)}&quot; and Section C
							will list each bag below.
						</p>
					)}
					{automaticLines.length > 0 && (
						<section
							aria-labelledby="automatic-lines-heading"
							className="rounded-md border bg-muted/40 p-3"
						>
							<p
								id="automatic-lines-heading"
								className="mb-1 text-sm font-medium"
							>
								Added automatically from the bags and envelope
							</p>
							<p className="mb-1.5 text-xs text-muted-foreground">
								No need to type these. They print after your note, in this
								order. If your note has one of these lines, the up-to-date one
								prints instead.
							</p>
							<ul className="space-y-0.5 text-sm">
								{automaticLines.map((line) => (
									<li key={line}>{line}</li>
								))}
							</ul>
						</section>
					)}
					<div className="space-y-2">
						<Label htmlFor="additional_notes">Other Matters (Section C)</Label>
						<Textarea
							id="additional_notes"
							value={localNotes}
							onChange={(e) => {
								setLocalNotes(e.target.value);
								onFieldChange("additional_notes", e.target.value);
							}}
							onFocus={() => setNotesFocused(true)}
							onBlur={() => setNotesFocused(false)}
							placeholder="Enter section C notes for the certificate (e.g. subsample details)..."
							className={cn(
								"min-h-[100px] resize-y border-2 transition-colors",
								notesFocused
									? "border-emerald-500 ring-2 ring-emerald-500/25"
									: "border-input hover:border-muted-foreground/50"
							)}
							aria-describedby="additional-notes-hint"
						/>
						<div className="flex items-center gap-2">
							{Boolean(caseData?._isSavingNotes) && (
								<span className="flex items-center gap-1 text-xs text-amber-600">
									<Loader2 className="h-3 w-3 animate-spin" />
									Saving...
								</span>
							)}
							<p
								id="additional-notes-hint"
								className="text-xs text-muted-foreground"
							>
								Shown on the certificate under &quot;Other Matters&quot;. Prints
								&quot;None&quot; when this is empty and nothing is added
								automatically.
							</p>
						</div>
					</div>
				</div>
			</SectionCard>

			{/* Bulk Add Modal */}
			<BulkAddBagsModal
				open={bulkModalOpen}
				onOpenChange={setBulkModalOpen}
				existingTags={[]}
				existingBagsOnForm={totalBags}
				onAddBags={handleBulkAdd}
			/>
		</div>
	);
});
