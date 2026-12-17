import mongoose from "mongoose";

const runStepSchema = new mongoose.Schema(
  {
    runId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: "Run",
      required: true,
      index: true,
    },
    seq: { type: Number, required: true },
    nodeId: { type: String, required: true },
    type: { type: String, required: true },
    input: { type: mongoose.Schema.Types.Mixed, default: null },
    output: { type: mongoose.Schema.Types.Mixed, default: null },
    branch: { type: String, default: null },
    error: { type: mongoose.Schema.Types.Mixed, default: null },
    durationMs: { type: Number, default: 0 },
  },
  { minimize: false },
);

export const RunStep =
  mongoose.models.RunStep || mongoose.model("RunStep", runStepSchema);
