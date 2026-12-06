import type { ZodType } from "zod";
import { catalogSchema, seriesSchema, type Catalog, type SeriesPair } from "./resultsSchema";

export type DataLoadFailure = "notFound" | "unreachable" | "invalid";

const READER_MESSAGE: Record<DataLoadFailure, string> = {
  notFound:
    "The result files are missing. Run “uv run python -m scripts.export_ui_data” in the project folder, then reload this page.",
  unreachable: "The result files could not be read. Check that the page is still being served, then reload.",
  invalid:
    "The result files do not have the expected content. Re-create them with “uv run python -m scripts.export_ui_data”, then reload.",
};

/** A failure to read results, with its cause kept for the log and a message fit for the reader. */
export class DataLoadError extends Error {
  readonly failure: DataLoadFailure;
  readonly readerMessage: string;

  constructor(failure: DataLoadFailure, detail: string, cause?: unknown) {
    super(detail, { cause });
    this.name = "DataLoadError";
    this.failure = failure;
    this.readerMessage = READER_MESSAGE[failure];
  }
}

/** Reads the exported result files and checks them before the page uses them. */
export class ResultsRepository {
  private readonly baseUrl: string;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`;
  }

  loadCatalog(signal?: AbortSignal): Promise<Catalog> {
    return this.load("catalog.json", catalogSchema, signal);
  }

  loadSeries(vehicleId: string, routeId: string, signal?: AbortSignal): Promise<SeriesPair> {
    const file = `series/${encodeURIComponent(vehicleId)}__${encodeURIComponent(routeId)}.json`;
    return this.load(file, seriesSchema, signal);
  }

  private async load<T>(file: string, schema: ZodType<T>, signal?: AbortSignal): Promise<T> {
    const url = `${this.baseUrl}${file}`;
    let response: Response;
    try {
      response = await fetch(url, { signal });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw error;
      }
      throw new DataLoadError("unreachable", `Request for ${url} failed`, error);
    }
    if (response.status === 404) {
      throw new DataLoadError("notFound", `${url} does not exist`);
    }
    if (!response.ok) {
      throw new DataLoadError("unreachable", `${url} answered with status ${response.status}`);
    }
    let content: unknown;
    try {
      content = await response.json();
    } catch (error) {
      // A development server answers a missing file with its HTML page, which is not JSON.
      throw new DataLoadError("notFound", `${url} is not a JSON file`, error);
    }
    const parsed = schema.safeParse(content);
    if (!parsed.success) {
      throw new DataLoadError("invalid", `${url}: ${parsed.error.message}`, parsed.error);
    }
    return parsed.data;
  }
}
