/** Number formats used across the page, so the same quantity always reads the same way. */

const oneDecimal = new Intl.NumberFormat("en", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const twoDecimals = new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whole = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });

export function litresPer100Km(value: number): string {
  return twoDecimals.format(value);
}

export function litres(value: number): string {
  return twoDecimals.format(value);
}

export function kilometres(value: number): string {
  return oneDecimal.format(value);
}

export function wholeNumber(value: number): string {
  return whole.format(value);
}

/** Share of fuel saved against a reference, e.g. 15.2 for 15.2 % less. */
export function savingPercent(reference: number, value: number): number {
  return (100 * (reference - value)) / reference;
}

export function percent(value: number): string {
  return `${oneDecimal.format(value)} %`;
}

/** Travel time as "2 h 05 min" or "47 min". */
export function duration(minutes: number): string {
  const rounded = Math.round(minutes);
  const hours = Math.floor(rounded / 60);
  const rest = rounded % 60;
  return hours > 0 ? `${hours} h ${String(rest).padStart(2, "0")} min` : `${rest} min`;
}

/** A difference with its sign in the given number format, e.g. "+2.6", "−239" or "±0.00" when it rounds to nothing. */
export function signedDifference(value: number, format: (size: number) => string): string {
  const text = format(Math.abs(value));
  if (text === format(0)) {
    return `±${text}`;
  }
  return `${value > 0 ? "+" : "−"}${text}`;
}

/** A difference in minutes with its sign, e.g. "+2.6 min" or "±0.0 min". */
export function minutesDifference(minutes: number): string {
  return `${signedDifference(minutes, (size) => oneDecimal.format(size))} min`;
}
