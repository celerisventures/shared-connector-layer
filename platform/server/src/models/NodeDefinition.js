import mongoose from "mongoose";

/**
 * One block in the workflow editor's palette.
 *
 * A block is data: how it looks and what its form asks for. What it does when
 * a flow runs is its `executor`, one of the node types in
 * `workflows/nodeTypes.js`. Code is never read from here.
 */
const fieldSchema = new mongoose.Schema(
  {
    name: { type: String, required: true },
    label: { type: String, default: null },
    help: { type: String, default: null },
    default: { type: mongoose.Schema.Types.Mixed, default: null },
    hidden: { type: Boolean, default: false },
    required: { type: Boolean, default: false },
    options: { type: [String], default: undefined },
  },
  { _id: false },
);

const nodeDefinitionSchema = new mongoose.Schema(
  {
    key: { type: String, required: true, unique: true, trim: true },
    executor: {
      type: String,
      required: true,
      enum: ["trigger", "condition", "action", "end"],
    },
    label: { type: String, required: true, trim: true, maxlength: 60 },
    description: { type: String, default: "", maxlength: 200 },
    icon: { type: String, default: "bolt" },
    color: { type: String, default: "gray" },
    order: { type: Number, default: 100 },
    enabled: { type: Boolean, default: true },
    // Seeded by the platform: can be edited and disabled, not deleted.
    builtin: { type: Boolean, default: false },
    // Action blocks only: preset the connector and/or skill.
    connector: { type: String, default: null },
    skill: { type: String, default: null },
    fields: { type: [fieldSchema], default: [] },
  },
  { timestamps: true, minimize: false },
);

export const NodeDefinition =
  mongoose.models.NodeDefinition ||
  mongoose.model("NodeDefinition", nodeDefinitionSchema, "node_definitions");
