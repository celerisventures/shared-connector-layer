import mongoose from "mongoose";

/**
 * How one app (a connector, e.g. "gmail") and its operations look in the
 * workflow editor. What exists comes from the Connector Service catalog;
 * this only names, orders, hides and tunes it.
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

const operationSchema = new mongoose.Schema(
  {
    skill: { type: String, required: true },
    label: { type: String, default: null },
    description: { type: String, default: null },
    enabled: { type: Boolean, default: true },
    fields: { type: [fieldSchema], default: [] },
  },
  { _id: false },
);

const providerSettingSchema = new mongoose.Schema(
  {
    connector: { type: String, required: true, unique: true },
    label: { type: String, default: null },
    description: { type: String, default: null },
    color: { type: String, default: null },
    order: { type: Number, default: 100 },
    enabled: { type: Boolean, default: true },
    operations: { type: [operationSchema], default: [] },
  },
  { timestamps: true, minimize: false },
);

export const ProviderSetting =
  mongoose.models.ProviderSetting ||
  mongoose.model("ProviderSetting", providerSettingSchema, "provider_settings");
