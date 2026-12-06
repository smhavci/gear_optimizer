import { z } from "zod";

/** Shape of the files written by scripts/export_ui_data.py; everything read from disk is checked against it. */

const planNumbersSchema = z.object({
  litres: z.number().positive(),
  litresPer100Km: z.number().positive(),
  minutes: z.number().positive(),
  stops: z.number().int().nonnegative(),
  gearChanges: z.number().int().nonnegative(),
});

const ceilingCaseSchema = planNumbersSchema.extend({
  kind: z.literal("ceiling"),
  delayShare: z.number().nonnegative(),
});

const followingCaseSchema = planNumbersSchema.extend({
  kind: z.literal("following"),
  lagSeconds: z.number().positive(),
  previewSeconds: z.number().positive().nullable(),
  litresPer100KmEngineOffLongStops: z.number().positive(),
  litresPer100KmEngineOffEveryStop: z.number().positive(),
});

const caseSchema = z.discriminatedUnion("kind", [ceilingCaseSchema, followingCaseSchema]);

const resultSchema = z.object({
  vehicleId: z.string().min(1),
  routeId: z.string().min(1),
  today: planNumbersSchema,
  gearsOnly: planNumbersSchema,
  cases: z.array(caseSchema).min(1),
});

const vehicleSchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  gearCount: z.number().int().positive(),
  ownShiftSchedule: z.boolean(),
});

const routeSchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  character: z.string(),
  kind: z.enum(["open", "traffic"]),
  distanceKm: z.number().positive(),
  meanSpeedKmh: z.number().positive(),
  totalClimbM: z.number().nonnegative(),
  line: z.object({
    km: z.array(z.number()).min(2),
    latitude: z.array(z.number().min(-90).max(90)).min(2),
    longitude: z.array(z.number().min(-180).max(180)).min(2),
  }),
  elevation: z.object({
    km: z.array(z.number()).min(2),
    metres: z.array(z.number()).min(2),
  }),
});

export const catalogSchema = z.object({
  vehicles: z.array(vehicleSchema).min(1),
  routes: z.array(routeSchema).min(1),
  results: z.array(resultSchema).min(1),
  mainCase: z.object({
    delayShare: z.number(),
    lagSeconds: z.number(),
    previewSeconds: z.number().nullable(),
  }),
});

const driveSeriesSchema = z
  .object({
    km: z.array(z.number()).min(2),
    speedKmh: z.array(z.number()).min(2),
    gear: z.array(z.number().int()).min(2),
    litres: z.array(z.number()).min(2),
  })
  .refine(
    (series) =>
      series.speedKmh.length === series.km.length &&
      series.gear.length === series.km.length &&
      series.litres.length === series.km.length,
    { message: "speed, gear and fuel must have one value per distance" },
  );

export const seriesSchema = z.object({
  today: driveSeriesSchema,
  planned: driveSeriesSchema,
});

export type PlanNumbers = z.infer<typeof planNumbersSchema>;
export type PlannedCase = z.infer<typeof caseSchema>;
export type FollowingCase = z.infer<typeof followingCaseSchema>;
export type VehicleRouteResult = z.infer<typeof resultSchema>;
export type Vehicle = z.infer<typeof vehicleSchema>;
export type Route = z.infer<typeof routeSchema>;
export type Catalog = z.infer<typeof catalogSchema>;
export type DriveSeries = z.infer<typeof driveSeriesSchema>;
export type SeriesPair = z.infer<typeof seriesSchema>;
