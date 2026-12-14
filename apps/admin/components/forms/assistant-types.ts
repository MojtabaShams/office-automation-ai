import type { FormDefinition, ValidationRule } from "../../app/lib/mock-forms";
import type { ProcessField } from "../../app/lib/mock-processes";

/** Full replacement produced by the Form Builder Agent (official schema draft). */
export type FormAssistantDraft = Partial<
  Pick<
    FormDefinition,
    | "title"
    | "description"
    | "department"
    | "version"
    | "submitLabel"
    | "helpText"
    | "applicantGuidance"
  >
> & {
  fields: ProcessField[];
};

export type FormAssistantChange =
  | {
      id: string;
      kind: "replace-form";
      form: FormAssistantDraft;
      summary: string;
      source?: ValidationRule["source"];
    }
  | { id: string; kind: "add-field"; sectionId: string; field: ProcessField; summary: string; source?: ValidationRule["source"] }
  | { id: string; kind: "update-field"; fieldId: string; before: Partial<ProcessField>; after: Partial<ProcessField>; summary: string; source?: ValidationRule["source"] }
  | { id: string; kind: "add-rule"; rule: ValidationRule; summary: string; source?: ValidationRule["source"] };

export type FormAssistantProposal = {
  id: string;
  summary: string;
  changes: FormAssistantChange[];
};

export type FormAssistantRequest = {
  prompt: string;
  files: File[];
  currentForm: FormAssistantRequestForm;
};

export type FormAssistantRequestForm = {
  id: string;
  title: string;
  formType: string;
  fields: ProcessField[];
  rules: ValidationRule[];
};