import type { ThemeColors } from "../../theme/useThemeColors";

export interface SavingClass {
  label: string;
  color: string;
}

/**
 * A stretch counts as "about the same" within this share of today's average consumption, and as "much" beyond the other.
 * The limits are set so the map shows where the saving is made even on a motorway, where the whole trip saves
 * only about 5 %: with wider limits nearly every stretch of such a road fell into "about the same".
 */
const SAME_SHARE = 0.03;
const MUCH_SHARE = 0.25;

/**
 * Sorts stretches of road by how much fuel the optimized drive saves there, measured against
 * today's average consumption on the whole road. Blue saves, red uses more, grey is about the same.
 */
export class SavingClasses {
  readonly classes: [SavingClass, SavingClass, SavingClass, SavingClass, SavingClass];
  private readonly averageLitresPer100Km: number;

  constructor(colors: ThemeColors, averageLitresPer100Km: number) {
    this.averageLitresPer100Km = averageLitresPer100Km;
    this.classes = [
      { label: "saves a lot", color: colors.savesMuch },
      { label: "saves", color: colors.saves },
      { label: "about the same", color: colors.neutral },
      { label: "uses more", color: colors.costs },
      { label: "uses a lot more", color: colors.costsMuch },
    ];
  }

  of(savedLitresPer100Km: number): SavingClass {
    const share = savedLitresPer100Km / this.averageLitresPer100Km;
    if (share >= MUCH_SHARE) {
      return this.classes[0];
    }
    if (share >= SAME_SHARE) {
      return this.classes[1];
    }
    if (share > -SAME_SHARE) {
      return this.classes[2];
    }
    return share > -MUCH_SHARE ? this.classes[3] : this.classes[4];
  }
}
