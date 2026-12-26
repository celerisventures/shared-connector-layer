const MATCH_TEXT = "{{trigger.subject}} {{trigger.text}}";

/** Starting points a user can copy. The user picks the connection in each action. */
export const TEMPLATES = [
  {
    id: "email-triage-keywords",
    name: "Email triage (keywords)",
    description:
      "Reply to pricing questions and complaints with a canned answer; leave everything else alone.",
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
          position: { x: 210, y: 120 },
        },
        {
          id: "reply-price",
          type: "action",
          name: "Reply: pricing",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: {
              messageId: "{{trigger.id}}",
              text: "Thanks for asking about pricing. Our team will send you the price list shortly.",
            },
          },
          position: { x: 430, y: 0 },
        },
        {
          id: "end-price",
          type: "end",
          name: "Done: pricing",
          config: { result: "Pricing reply sent" },
          position: { x: 650, y: 0 },
        },
        {
          id: "cond-complaint",
          type: "condition",
          name: "Is a complaint?",
          config: { field: MATCH_TEXT, operator: "contains", value: "complaint" },
          position: { x: 430, y: 230 },
        },
        {
          id: "reply-complaint",
          type: "action",
          name: "Reply: complaint",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: {
              messageId: "{{trigger.id}}",
              text: "We're sorry to hear that. We have passed your complaint to our team and will be in touch.",
            },
          },
          position: { x: 650, y: 190 },
        },
        {
          id: "end-complaint",
          type: "end",
          name: "Done: complaint",
          config: { result: "Complaint reply sent" },
          position: { x: 870, y: 190 },
        },
        {
          id: "end-other",
          type: "end",
          name: "Done: other",
          config: { result: "No rule matched" },
          position: { x: 650, y: 330 },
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
  {
    id: "auto-acknowledge",
    name: "Acknowledge every email",
    description: "Send a short \"we got your message\" reply to each new email.",
    flow: {
      nodes: [
        {
          id: "trigger",
          type: "trigger",
          name: "New email",
          config: { source: "email" },
          position: { x: 0, y: 80 },
        },
        {
          id: "reply-ack",
          type: "action",
          name: "Reply: received",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: {
              messageId: "{{trigger.id}}",
              text: "Thanks for your email. We've received it and will get back to you soon.",
            },
          },
          position: { x: 260, y: 80 },
        },
        {
          id: "end",
          type: "end",
          name: "Done",
          config: { result: "Acknowledgement sent" },
          position: { x: 520, y: 80 },
        },
      ],
      edges: [
        { from: "trigger", to: "reply-ack" },
        { from: "reply-ack", to: "end" },
      ],
    },
  },
  {
    id: "blank",
    name: "Untitled workflow",
    description: "An empty canvas: choose a trigger, then add the steps.",
    // Empty: the first step the person adds is the trigger they choose.
    flow: { nodes: [], edges: [] },
  },
];
