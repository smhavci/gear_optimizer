import { useEffect, useState } from "react";
import { DataLoadError } from "./ResultsRepository";

export type Loaded<T> = { status: "loading" } | { status: "ready"; value: T } | { status: "failed"; readerMessage: string };

type Outcome<T> = { status: "ready"; value: T } | { status: "failed"; readerMessage: string };

const UNEXPECTED_MESSAGE = "Something unexpected went wrong while reading the results. Reload the page to try again.";

/** Runs a load whenever `key` changes; until the load for the current key ends, the state is "loading". */
export function useLoaded<T>(key: string, load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [finished, setFinished] = useState<{ key: string; outcome: Outcome<T> } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal)
      .then((value) => setFinished({ key, outcome: { status: "ready", value } }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        console.error("Reading results failed", error);
        const readerMessage = error instanceof DataLoadError ? error.readerMessage : UNEXPECTED_MESSAGE;
        setFinished({ key, outcome: { status: "failed", readerMessage } });
      });
    return () => controller.abort();
    // `load` is recreated on every render; `key` names what it loads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return finished !== null && finished.key === key ? finished.outcome : { status: "loading" };
}
