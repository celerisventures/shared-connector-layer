import mongoose from "mongoose";

const connectionOwnerSchema = new mongoose.Schema(
  {
    connectionId: { type: String, required: true, unique: true },
    userId: {
      type: mongoose.Schema.Types.ObjectId,
      ref: "User",
      required: true,
      index: true,
    },
  },
  { timestamps: true },
);

export const ConnectionOwner =
  mongoose.models.ConnectionOwner ||
  mongoose.model("ConnectionOwner", connectionOwnerSchema);
