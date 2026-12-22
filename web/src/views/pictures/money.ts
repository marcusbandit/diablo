/** A price as the hub writes it (hub/parts/pictures/catalog.py): a tenth of a cent below ten cents, a cent above. */
export const money = (value: number): string => (value >= 0.0995 || value === 0 ? `$${value.toFixed(2)}` : `$${value.toFixed(3)}`);
