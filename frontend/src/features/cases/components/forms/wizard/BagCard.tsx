import { useState } from "react";
import { Trash2, Check, Pencil, Package } from "lucide-react";
import { Input } from "@/shared/components/ui/input";
import {
	Select,
	SelectContent,
	SelectItem,
	SelectTrigger,
	SelectValue,
} from "@/shared/components/ui/select";
import { Button } from "@/shared/components/ui/button";
import { Badge } from "@/shared/components/ui/badge";
import type {
	DrugBag,
	DrugBagUpdateRequest,
	BotanicalDetermination,
	DrugBagContentType,
} from "../../../types/drugBags.types";
import {
	DETERMINATION_HELP,
	DETERMINATION_OPTIONS,
	getDeterminationLabel,
} from "../../../constants/determinations";
import { canHaveFemalePlants } from "./bulkAddBags.utils";

// Full label maps — used only to resolve human-readable labels for display of
// legacy/imported values. The backend's *_display fields take precedence.
const CONTENT_TYPE_LABELS: Record<string, string> = {
	plant: "Plant",
	plant_material: "Plant Material",
	cutting: "Cutting",
	stalk: "Stalk",
	stem: "Stem",
	seed: "Seed",
	seed_material: "Seed Material",
	unknown_seed: "Unknown Seed",
	seedling: "Seedling",
	head: "Head",
	rootball: "Rootball",
	poppy: "Poppy",
	poppy_plant: "Poppy Plant",
	poppy_capsule: "Poppy Capsule",
	poppy_head: "Poppy Head",
	poppy_seed: "Poppy Seed",
	mushroom: "Mushroom",
	tablet: "Tablet",
	unknown: "Other",
	unsure: "Unsure",
};

// Simplified options shown when adding/editing a bag. The backend keeps the full
// set of choices, so legacy values remain valid.
const CONTENT_TYPE_OPTIONS: { value: DrugBagContentType; label: string }[] = [
	{ value: "plant", label: "Plant" },
	{ value: "plant_material", label: "Plant Material" },
	{ value: "seed", label: "Seed" },
	{ value: "unknown", label: "Other" },
];

const TAG_PATTERN = /^[a-zA-Z0-9\s-]*$/;

const getContentTypeLabel = (value: string): string =>
	CONTENT_TYPE_LABELS[value] ?? value;

/** Build select options, appending the current value if it's a legacy one not
 * in the simplified list, so editing never silently drops it. */
const withCurrent = <T extends string>(
	options: { value: T; label: string }[],
	current: T,
	labelFor: (v: string) => string
): { value: T; label: string }[] =>
	options.some((o) => o.value === current)
		? options
		: [...options, { value: current, label: labelFor(current) }];

interface BagCardProps {
	bag: DrugBag;
	onUpdateBag: (bagId: number, data: DrugBagUpdateRequest) => void;
	onCreateAssessment: (
		bagId: number,
		determination: BotanicalDetermination
	) => void;
	onUpdateAssessment: (
		assessmentId: number,
		determination: BotanicalDetermination
	) => void;
	onDeleteBag: (bagId: number) => void;
	onConfirmUnsaved?: (data: {
		seal_tag_numbers: string;
		new_seal_tag_numbers: string;
		content_type: DrugBagContentType;
		determination: BotanicalDetermination;
		contains_female_plants: boolean;
	}) => void;
	isUnsaved?: boolean;
	/** True while a save is in flight — disables Confirm to prevent double-submit. */
	isSaving?: boolean;
	/** The bag is on a form imported from the old system. */
	isLegacy?: boolean;
}

export const BagCard = ({
	bag,
	onUpdateBag,
	onCreateAssessment,
	onUpdateAssessment,
	onDeleteBag,
	onConfirmUnsaved,
	isUnsaved = false,
	isSaving = false,
	isLegacy = false,
}: BagCardProps) => {
	const hasResult =
		!!bag.assessment?.determination &&
		bag.assessment.determination !== "pending";
	// An imported bag whose old certificate gave no result, or did not say which
	// of its results applies to this bag, waits for a person to set it.
	const needsReview =
		isLegacy && (!hasResult || bag.assessment?.determination === "mixed");

	// Unsaved bags always start open; server-persisted start closed
	const [isEditing, setIsEditing] = useState(isUnsaved);
	const [originalTag, setOriginalTag] = useState(bag.seal_tag_numbers);
	const [newTag, setNewTag] = useState(bag.new_seal_tag_numbers ?? "");
	const [contentType, setContentType] = useState<DrugBagContentType>(
		bag.content_type
	);
	const [determination, setDetermination] = useState<BotanicalDetermination>(
		(bag.assessment?.determination as BotanicalDetermination) ?? "pending"
	);
	const [tagError, setTagError] = useState<string | null>(null);
	const [newTagError, setNewTagError] = useState<string | null>(null);
	const [femalePlants, setFemalePlants] = useState(
		bag.contains_female_plants ?? false
	);

	const validateTagFormat = (
		value: string,
		fieldName: string
	): string | null => {
		if (value && !TAG_PATTERN.test(value)) {
			return `${fieldName} can only contain letters, numbers, spaces, and hyphens`;
		}
		return null;
	};

	const validateTagUniqueness = (value: string): boolean => {
		const formatErr = validateTagFormat(value, "Original tag");
		if (formatErr) {
			setTagError(formatErr);
			return false;
		}
		setTagError(null);
		return true;
	};

	const handleOriginalTagChange = (value: string) => {
		setOriginalTag(value);
		const err = validateTagFormat(value, "Original tag");
		if (err) setTagError(err);
		else setTagError(null);
		// Keep the in-memory store in sync so "Confirm All" sees the typed value.
		if (isUnsaved) onUpdateBag(bag.id, { seal_tag_numbers: value });
	};

	const handleNewTagChange = (value: string) => {
		setNewTag(value);
		const err = validateTagFormat(value, "New tag");
		if (err) {
			setNewTagError(err);
		} else {
			setNewTagError(null);
		}
		if (isUnsaved) onUpdateBag(bag.id, { new_seal_tag_numbers: value });
	};

	const handleOriginalTagBlur = () => {
		validateTagUniqueness(originalTag);
	};

	// Female plants only apply to cannabis plant content, so the flag is
	// cleared on save when the content type or result rules it out.
	const femalePlantsApply = canHaveFemalePlants(contentType, determination);
	const femalePlantsToSave = femalePlantsApply && femalePlants;

	const handleConfirm = () => {
		if (!validateTagUniqueness(originalTag)) return;

		if (isUnsaved && onConfirmUnsaved) {
			onConfirmUnsaved({
				seal_tag_numbers: originalTag,
				new_seal_tag_numbers: newTag,
				content_type: contentType,
				determination: determination,
				contains_female_plants: femalePlantsToSave,
			});
			return;
		}

		// For server-persisted bags: update fields
		const updates: DrugBagUpdateRequest = {};
		if (originalTag !== bag.seal_tag_numbers)
			updates.seal_tag_numbers = originalTag;
		if (newTag !== (bag.new_seal_tag_numbers ?? ""))
			updates.new_seal_tag_numbers = newTag || null;
		if (contentType !== bag.content_type) updates.content_type = contentType;
		if (femalePlantsToSave !== (bag.contains_female_plants ?? false))
			updates.contains_female_plants = femalePlantsToSave;

		if (Object.keys(updates).length > 0) {
			onUpdateBag(bag.id, updates);
		}

		// Persist determination change
		const currentDetermination = bag.assessment?.determination ?? "pending";
		if (determination !== currentDetermination && determination !== "pending") {
			if (bag.assessment) {
				onUpdateAssessment(bag.assessment.id, determination);
			} else {
				onCreateAssessment(bag.id, determination);
			}
		}

		// Close back to summary view
		setIsEditing(false);
	};

	// Validation state
	const hasTagFormatErrors = !!tagError || !!newTagError;
	const isPendingDetermination = !determination || determination === "pending";
	const isFormComplete = !!(
		originalTag.trim() &&
		newTag.trim() &&
		contentType &&
		!isPendingDetermination &&
		!hasTagFormatErrors
	);

	const cardClassName = isUnsaved
		? "rounded-lg border-2 border-dashed border-amber-400 p-4 bg-card relative"
		: "rounded-lg border p-4 bg-card";

	const originalTagId = `original-tag-${bag.id}`;
	const originalTagErrorId = `original-tag-error-${bag.id}`;
	const newTagId = `new-tag-${bag.id}`;
	const contentTypeId = `content-type-${bag.id}`;
	const determinationId = `determination-${bag.id}`;

	// ============================================================================
	// CLOSED STATE — Summary view
	// ============================================================================
	if (!isEditing) {
		return (
			<div className={cardClassName}>
				<div className="flex items-center justify-between gap-4">
					<div className="flex items-center gap-3 min-w-0">
						<Package className="h-5 w-5 text-muted-foreground shrink-0" />
						<div className="min-w-0">
							<div className="flex items-center gap-2 flex-wrap">
								<span className="font-medium text-sm truncate">
									{bag.seal_tag_numbers || "[No tag]"}
								</span>
								<span className="text-muted-foreground text-xs">→</span>
								<span className="text-sm text-muted-foreground truncate">
									{bag.new_seal_tag_numbers || "[No new tag]"}
								</span>
							</div>
							<div className="flex items-center gap-2 mt-1 flex-wrap">
								<Badge
									variant="outline"
									className="text-xs capitalize bg-gray-50 dark:bg-gray-800 dark:text-gray-200"
								>
									{bag.content_type_display ||
										getContentTypeLabel(bag.content_type)}
								</Badge>
								<Badge
									variant="outline"
									className={`text-xs ${needsReview ? "bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800" : hasResult ? "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800" : "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800"}`}
								>
									{needsReview
										? "Needs review: set the result from the old certificate"
										: bag.assessment?.determination_display ||
											getDeterminationLabel(
												bag.assessment?.determination ?? "pending"
											)}
								</Badge>
								{bag.contains_female_plants && (
									<Badge
										variant="outline"
										className="text-xs bg-pink-50 text-pink-700 border-pink-200 dark:bg-pink-950/40 dark:text-pink-300 dark:border-pink-800"
									>
										♀ Female
									</Badge>
								)}
							</div>
						</div>
					</div>
					<div className="flex items-center gap-2 shrink-0">
						<Button
							type="button"
							variant="outline"
							size="sm"
							onClick={() => setIsEditing(true)}
							aria-label="Edit bag"
							className="h-9"
						>
							<Pencil className="mr-1 h-3.5 w-3.5" />
							Edit
						</Button>
						<Button
							type="button"
							variant="destructive"
							size="sm"
							onClick={() => onDeleteBag(bag.id)}
							aria-label="Delete bag"
							className="h-9"
						>
							<Trash2 className="h-3.5 w-3.5" />
						</Button>
					</div>
				</div>
			</div>
		);
	}

	// ============================================================================
	// OPEN STATE — Form view
	// ============================================================================
	return (
		<div className={`${cardClassName} space-y-3`}>
			{isUnsaved && (
				<span className="absolute -top-1.5 -right-1.5 h-3 w-3 rounded-full bg-amber-400" />
			)}

			{/* Original Tag */}
			<div className="space-y-1">
				<label htmlFor={originalTagId} className="text-sm font-medium">
					Original Tag
				</label>
				<Input
					id={originalTagId}
					value={originalTag}
					onChange={(e) => handleOriginalTagChange(e.target.value)}
					onBlur={handleOriginalTagBlur}
					aria-invalid={!!tagError}
					aria-describedby={tagError ? originalTagErrorId : undefined}
				/>
				{tagError && (
					<p
						id={originalTagErrorId}
						className="text-sm text-red-600"
						role="alert"
					>
						{tagError}
					</p>
				)}
			</div>

			{/* New Tag */}
			<div className="space-y-1">
				<label htmlFor={newTagId} className="text-sm font-medium">
					New Tag
				</label>
				<Input
					id={newTagId}
					value={newTag}
					onChange={(e) => handleNewTagChange(e.target.value)}
					aria-invalid={!!newTagError}
					aria-describedby={newTagError ? `${newTagId}-error` : undefined}
				/>
				{newTagError && (
					<p
						id={`${newTagId}-error`}
						className="text-sm text-red-600"
						role="alert"
					>
						{newTagError}
					</p>
				)}
			</div>

			{/* Content Type */}
			<div className="space-y-1">
				<label htmlFor={contentTypeId} className="text-sm font-medium">
					Content Type
				</label>
				<Select
					value={contentType}
					onValueChange={(value) => {
						setContentType(value as DrugBagContentType);
						if (isUnsaved)
							onUpdateBag(bag.id, {
								content_type: value as DrugBagContentType,
							});
					}}
				>
					<SelectTrigger id={contentTypeId}>
						<SelectValue placeholder="Select content type" />
					</SelectTrigger>
					<SelectContent>
						{withCurrent(
							CONTENT_TYPE_OPTIONS,
							contentType,
							getContentTypeLabel
						).map((option) => (
							<SelectItem key={option.value} value={option.value}>
								{option.label}
							</SelectItem>
						))}
					</SelectContent>
				</Select>
			</div>

			{/* Determination */}
			<div className="space-y-1">
				<label htmlFor={determinationId} className="text-sm font-medium">
					Determination
				</label>
				<Select
					value={determination}
					onValueChange={(value) => {
						setDetermination(value as BotanicalDetermination);
						if (isUnsaved)
							onCreateAssessment(bag.id, value as BotanicalDetermination);
					}}
				>
					<SelectTrigger id={determinationId}>
						<SelectValue placeholder="Select determination" />
					</SelectTrigger>
					<SelectContent>
						{withCurrent(
							DETERMINATION_OPTIONS,
							determination,
							getDeterminationLabel
						).map((option) => (
							<SelectItem key={option.value} value={option.value}>
								{option.label}
							</SelectItem>
						))}
					</SelectContent>
				</Select>
				{isPendingDetermination && (
					<p className="text-sm text-amber-600" role="alert">
						Please select a valid determination — &quot;Pending Assessment&quot;
						is not allowed
					</p>
				)}
				<p className="text-xs text-muted-foreground">{DETERMINATION_HELP}</p>
			</div>

			{/* Female Plants Toggle — only for cannabis plant content */}
			{femalePlantsApply && (
				<div className="flex items-center gap-2 pt-1">
					<input
						type="checkbox"
						id={`female-plants-${String(bag.id)}`}
						checked={femalePlants}
						onChange={(e) => {
							setFemalePlants(e.target.checked);
							if (isUnsaved) {
								onUpdateBag(bag.id, {
									contains_female_plants: e.target.checked,
								});
							}
						}}
						className="h-4 w-4 rounded border-gray-300 text-green-600 focus:ring-green-500 cursor-pointer"
					/>
					<label
						htmlFor={`female-plants-${String(bag.id)}`}
						className="text-sm text-muted-foreground cursor-pointer select-none"
					>
						Contains female plants
					</label>
				</div>
			)}

			{/* Action Buttons */}
			<div className="flex justify-end items-center gap-2">
				{!isUnsaved && (
					<Button
						type="button"
						variant="outline"
						size="sm"
						onClick={() => {
							// Reset to original values and close
							setOriginalTag(bag.seal_tag_numbers);
							setNewTag(bag.new_seal_tag_numbers ?? "");
							setContentType(bag.content_type);
							setDetermination(
								(bag.assessment?.determination as BotanicalDetermination) ??
									"pending"
							);
							setTagError(null);
							setNewTagError(null);
							setIsEditing(false);
						}}
						className="h-9"
					>
						Cancel
					</Button>
				)}
				<Button
					type="button"
					variant="default"
					size="sm"
					onClick={handleConfirm}
					disabled={!isFormComplete || isSaving}
					aria-label={isUnsaved ? "Confirm bag" : "Update bag"}
					className="h-9"
				>
					<Check className="mr-1 h-4 w-4" />
					{isSaving ? "Saving..." : isUnsaved ? "Confirm" : "Update"}
				</Button>
				<Button
					type="button"
					variant="destructive"
					size="sm"
					onClick={() => onDeleteBag(bag.id)}
					aria-label="Delete bag"
					className="h-9"
				>
					<Trash2 className="h-4 w-4" />
				</Button>
			</div>
		</div>
	);
};
