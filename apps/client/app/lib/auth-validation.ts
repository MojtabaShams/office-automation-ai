const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
const ARABIC_INDIC_DIGITS = "٠١٢٣٤٥٦٧٨٩";

export function normalizeNationalIdDigits(value: string): string {
  return Array.from(value, (character) => {
    const persianIndex = PERSIAN_DIGITS.indexOf(character);
    if (persianIndex >= 0) return String(persianIndex);

    const arabicIndex = ARABIC_INDIC_DIGITS.indexOf(character);
    return arabicIndex >= 0 ? String(arabicIndex) : character;
  }).join("");
}

export function isValidNationalId(value: string): boolean {
  const code = normalizeNationalIdDigits(value);
  return /^\d{10}$/.test(code);
}

export function registrationPasswordChecks(password: string) {
  return [
    {
      key: "length",
      label: "حداقل ۸ نویسه",
      passed: Array.from(password).length >= 8,
    },
    { key: "letter", label: "حداقل یک حرف", passed: /\p{L}/u.test(password) },
    { key: "number", label: "حداقل یک عدد", passed: /\p{N}/u.test(password) },
    {
      key: "symbol",
      label: "حداقل یک نماد مانند @ یا !",
      passed: /[^\p{L}\p{N}\s]/u.test(password),
    },
  ];
}
