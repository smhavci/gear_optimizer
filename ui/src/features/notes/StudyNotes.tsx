import type { Route } from "../../data/resultsSchema";
import { Card } from "../../shared/Card";
import "./StudyNotes.css";

const ALWAYS: string[] = [
  "“Today” is not a measurement. It is the same vehicle model driving the given speed with a factory-like gear schedule, so every saving is model against model.",
  "For vehicles marked * no shift recording was available; their “today” gear behaviour is borrowed from a similar vehicle.",
  "The results are on the cautious side: a finer calculation grid was checked and gave slightly larger savings, not smaller ones.",
];

const OPEN_ROAD: string[] = [
  "Today's driver on this road is a generated brisk driver who keeps to the speed limit and to comfortable bend speeds; no recorded trip was used.",
  "The optimized drive is never faster than that driver at any place. Its saving comes from easing off earlier and climbing more gently, paid for with the stated extra travel time.",
];

const TRAFFIC: string[] = [
  "The traffic on this road is built from official EPA city driving cycles, repeated to match the evening rush-hour average speed reported for Istanbul; it is not a recording of this road.",
  "Within the seconds it can see ahead, the car knows exactly what the car in front will do. Other cars cutting into the gap are not modelled.",
];

/** What a reader must know to take the numbers for what they are. */
export function StudyNotes({ route }: { route: Route }) {
  const notes = [...ALWAYS, ...(route.kind === "traffic" ? TRAFFIC : OPEN_ROAD)];
  return (
    <Card title="How to read these numbers">
      <ul className="notes">
        {notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </Card>
  );
}
