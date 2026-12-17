const MATCH_TEXT = "{{trigger.subject}} {{trigger.body}}";

/** Starting points a user can copy. The user picks the connection in each action. */
export const TEMPLATES = [
  {
    id: "email-triage-keywords",
    name: "Email triage (keywords)",
    flow: {
      nodes: [
        {
          id: "trigger",
          type: "trigger",
          name: "New email",
          config: { source: "email" },
          position: { x: 0, y: 120 },
        },
        {
          id: "cond-price",
          type: "condition",
          name: "Asks about price?",
          config: { field: MATCH_TEXT, operator: "contains", value: "price" },
          position: { x: 260, y: 120 },
        },
        {
          id: "reply-price",
          type: "action",
          name: "Reply: pricing",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: {
              messageId: "{{trigger.messageId}}",
              text: "Thanks for asking about pricing. Our team will send you the price list shortly.",
            },
          },
          position: { x: 560, y: 0 },
        },
        {
          id: "end-price",
          type: "end",
          name: "Done: pricing",
          config: { result: "Pricing reply sent" },
          position: { x: 860, y: 0 },
        },
        {
          id: "cond-complaint",
          type: "condition",
          name: "Is a complaint?",
          config: { field: MATCH_TEXT, operator: "contains", value: "complaint" },
          position: { x: 560, y: 240 },
        },
        {
          id: "reply-complaint",
          type: "action",
          name: "Reply: complaint",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: {
              messageId: "{{trigger.messageId}}",
              text: "We're sorry to hear that. We have passed your complaint to our team and will be in touch.",
            },
          },
          position: { x: 860, y: 180 },
        },
        {
          id: "end-complaint",
          type: "end",
          name: "Done: complaint",
          config: { result: "Complaint reply sent" },
          position: { x: 1160, y: 180 },
        },
        {
          id: "end-other",
          type: "end",
          name: "Done: other",
          config: { result: "No rule matched" },
          position: { x: 860, y: 340 },
        },
      ],
      edges: [
        { from: "trigger", to: "cond-price" },
        { from: "cond-price", branch: "true", to: "reply-price" },
        { from: "cond-price", branch: "false", to: "cond-complaint" },
        { from: "reply-price", to: "end-price" },
        { from: "cond-complaint", branch: "true", to: "reply-complaint" },
        { from: "cond-complaint", branch: "false", to: "end-other" },
        { from: "reply-complaint", to: "end-complaint" },
      ],
    },
  },
];
