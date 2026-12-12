import mongoose from "mongoose";

const apiKeySchema = new mongoose.Schema(
  {
    name: { type: String, required: true, trim: true },
    productId: { type: String, required: true, trim: true, lowercase: true },
    keyPrefix: { type: String, required: true },
    secretHash: { type: String, required: true },
    createdBy: { type: String, required: true },
  },
  { timestamps: { createdAt: true, updatedAt: false } },
);

apiKeySchema.index({ productId: 1, createdAt: -1 });

export const ApiKey =
  mongoose.models.ApiKey || mongoose.model("ApiKey", apiKeySchema);
