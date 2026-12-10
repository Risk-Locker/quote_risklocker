export type VehicleCategoryValue =
  | "Car"
  | "NonSaloonCar"
  | "EVSaloonCar"
  | "EVNonSaloonCar"
  | "Motorcycle"
  | "EVMotorcycle"
  | "Lorry"
  | "EVCommercial";

export type OwnershipTypeValue = "Private" | "Company";

export const VEHICLE_CATEGORIES: ReadonlyArray<{
  value: VehicleCategoryValue;
  label: string;
  shortLabel: string;
  defaultOwnership: OwnershipTypeValue;
  isEV: boolean;
}> = [
  {
    value: "Car",
    label: "Passenger Car (Saloon / Sedan)",
    shortLabel: "Passenger Car",
    defaultOwnership: "Private",
    isEV: false,
  },
  {
    value: "NonSaloonCar",
    label: "Passenger Car (SUV / MPV / Van)",
    shortLabel: "SUV / MPV",
    defaultOwnership: "Private",
    isEV: false,
  },
  {
    value: "EVSaloonCar",
    label: "Electric Car (EV Saloon)",
    shortLabel: "EV Saloon",
    defaultOwnership: "Private",
    isEV: true,
  },
  {
    value: "EVNonSaloonCar",
    label: "Electric Car (EV SUV / MPV)",
    shortLabel: "EV SUV / MPV",
    defaultOwnership: "Private",
    isEV: true,
  },
  {
    value: "Motorcycle",
    label: "Motorcycle / Scooter",
    shortLabel: "Motorcycle",
    defaultOwnership: "Private",
    isEV: false,
  },
  {
    value: "EVMotorcycle",
    label: "Electric Motorcycle (EV)",
    shortLabel: "EV Motorcycle",
    defaultOwnership: "Private",
    isEV: true,
  },
  {
    value: "Lorry",
    label: "Lorry / Commercial Goods Vehicle",
    shortLabel: "Lorry / Commercial",
    defaultOwnership: "Company",
    isEV: false,
  },
  {
    value: "EVCommercial",
    label: "Electric Commercial (EV Lorry / Van)",
    shortLabel: "EV Commercial",
    defaultOwnership: "Company",
    isEV: true,
  },
];

export const OWNERSHIP_OPTIONS: ReadonlyArray<{
  value: OwnershipTypeValue;
  label: string;
}> = [
  { value: "Private", label: "Private / Individual" },
  { value: "Company", label: "Company / Commercial" },
];

export function normalizeOwnershipType(
  raw?: string | null
): OwnershipTypeValue | null {
  const s = (raw || "").trim().toLowerCase();
  if (!s) return null;
  if (
    s === "company" ||
    s === "commercial" ||
    s === "corporate" ||
    s === "business" ||
    s === "corp"
  ) {
    return "Company";
  }
  if (
    s === "private" ||
    s === "individual" ||
    s === "personal" ||
    s === "persendirian"
  ) {
    return "Private";
  }
  return null;
}

export function isLorryCategory(category?: string | null): boolean {
  const low = (category || "").trim().toLowerCase();
  return (
    low === "lorry" ||
    low === "evcommercial" ||
    low === "commercial" ||
    low === "truck" ||
    low.includes("lorry") ||
    low.includes("truck") ||
    low.includes("prime mover")
  );
}

export function isMotorcycleCategory(category?: string | null): boolean {
  const low = (category || "").trim().toLowerCase();
  return (
    low === "motorcycle" ||
    low === "companymotorcycle" ||
    low === "evmotorcycle" ||
    low.includes("motorcycle") ||
    low.includes("motorbike") ||
    low.includes("scooter") ||
    low.includes("kapcai") ||
    low.includes("moped")
  );
}

export function isMotorcycleOrLorryType(vehicleType?: string | null): boolean {
  return isMotorcycleCategory(vehicleType) || isLorryCategory(vehicleType);
}

export function splitVehicleType(
  rawVehicleType?: string | null,
  rawOwnershipType?: string | null
): { category: VehicleCategoryValue; ownership: OwnershipTypeValue } {
  const vt = (rawVehicleType || "").trim();
  const vtLow = vt.toLowerCase();
  const explicitOwn = normalizeOwnershipType(rawOwnershipType);

  let category: VehicleCategoryValue = "Car";
  let impliedOwn: OwnershipTypeValue | null = null;

  if (vtLow === "evcommercial" || vtLow.includes("ev commercial")) {
    category = "EVCommercial";
    impliedOwn = "Company";
  } else if (
    vtLow === "lorry" ||
    vtLow === "commercial" ||
    vtLow === "truck" ||
    vtLow.includes("lorry") ||
    vtLow.includes("truck")
  ) {
    category = "Lorry";
    impliedOwn = "Company";
  } else if (vtLow === "evmotorcycle" || vtLow.includes("ev motorcycle")) {
    category = "EVMotorcycle";
  } else if (vtLow === "companymotorcycle") {
    category = "Motorcycle";
    impliedOwn = "Company";
  } else if (isMotorcycleCategory(vt)) {
    category = "Motorcycle";
  } else if (vtLow === "evnonsalooncar" || vtLow.includes("ev non-saloon") || vtLow.includes("ev suv")) {
    category = "EVNonSaloonCar";
  } else if (vtLow === "evsalooncar" || vtLow === "evcar" || vtLow === "ev" || vtLow.includes("ev saloon")) {
    category = "EVSaloonCar";
  } else if (vtLow === "nonsalooncar" || vtLow.includes("non-saloon") || vtLow.includes("suv") || vtLow.includes("mpv")) {
    category = "NonSaloonCar";
  } else if (vtLow === "companycar" || vtLow.includes("company")) {
    category = "Car";
    impliedOwn = "Company";
  } else {
    category = "Car";
  }

  const defaultOwn =
    VEHICLE_CATEGORIES.find((c) => c.value === category)?.defaultOwnership ??
    "Private";

  return {
    category,
    ownership: explicitOwn ?? impliedOwn ?? defaultOwn,
  };
}

export function combineVehicleCategoryOwnership(
  category: VehicleCategoryValue,
  ownership: OwnershipTypeValue
): string {
  if (category === "Car") {
    return ownership === "Company" ? "CompanyCar" : "Car";
  }
  if (category === "Motorcycle") {
    return ownership === "Company" ? "CompanyMotorcycle" : "Motorcycle";
  }
  return category;
}

export function formatVehicleBadgeLabel(
  rawVehicleType?: string | null,
  rawOwnershipType?: string | null
): string {
  const { category, ownership } = splitVehicleType(
    rawVehicleType,
    rawOwnershipType
  );
  const meta = VEHICLE_CATEGORIES.find((c) => c.value === category);
  const catLabel = meta?.shortLabel || "Passenger Car";
  return `${catLabel} · ${ownership}`;
}
