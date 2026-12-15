import { sampleApi } from "./sample.js";
import { httpApi } from "./http.js";

const useSample = import.meta.env.VITE_SAMPLE_DATA === "true";

export const api = useSample ? sampleApi : httpApi;
export { ApiError } from "./errors.js";
