/**
 * A real reply from `GET /v1/connectors`, in fake mode.
 *
 * Generated from the Connector Service so the stub answers what the service
 * actually answers, field order included: that order is the order a form
 * shows them in. Regenerate with the service running:
 *   curl -H "Authorization: Bearer <platform secret>" localhost:5100/v1/connectors
 */
export const CATALOG_FIXTURE = {
  "connectors": [
    {
      "actions": [
        {
          "input": [
            {
              "name": "target",
              "note": "Channel id or name, or a user id",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            }
          ],
          "name": "message.send",
          "output": {
            "ref": "SentMessage",
            "type": "object"
          },
          "required": [
            "target",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "channel.list",
          "output": {
            "ref": "ChannelPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "email",
              "required": true,
              "type": "text"
            }
          ],
          "name": "user.findByEmail",
          "output": {
            "ref": "ChatUser",
            "type": "object"
          },
          "required": [
            "email"
          ],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "slack",
      "passthrough": false,
      "type": "chat"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "target",
              "note": "Channel id or name, or a user id",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            }
          ],
          "name": "message.send",
          "output": {
            "ref": "SentMessage",
            "type": "object"
          },
          "required": [
            "target",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "channel.list",
          "output": {
            "ref": "ChannelPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "email",
              "required": true,
              "type": "text"
            }
          ],
          "name": "user.findByEmail",
          "output": {
            "ref": "ChatUser",
            "type": "object"
          },
          "required": [
            "email"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "target",
              "note": "Channel id or name",
              "required": true,
              "type": "text"
            }
          ],
          "name": "channel.watch",
          "output": {
            "type": "object"
          },
          "required": [
            "target"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "target",
              "note": "Channel id or name",
              "required": true,
              "type": "text"
            }
          ],
          "name": "channel.unwatch",
          "output": {
            "type": "object"
          },
          "required": [
            "target"
          ],
          "writes": false
        },
        {
          "input": [],
          "name": "channel.watched",
          "output": {
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "teams",
      "passthrough": false,
      "type": "chat"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "to",
              "note": "One or more email addresses",
              "of": {
                "type": "text"
              },
              "required": true,
              "type": "list"
            },
            {
              "name": "subject",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            },
            {
              "name": "cc",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "bcc",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "html",
              "note": "Optional HTML body; plain text is still sent",
              "type": "longtext"
            }
          ],
          "name": "email.send",
          "output": {
            "ref": "SendResult",
            "type": "object"
          },
          "required": [
            "to",
            "subject",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "messageId",
              "note": "The message being replied to",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            },
            {
              "name": "replyAll",
              "note": "Reply to everyone on the message",
              "type": "boolean"
            },
            {
              "name": "html",
              "type": "longtext"
            }
          ],
          "name": "email.reply",
          "output": {
            "ref": "SendResult",
            "type": "object"
          },
          "required": [
            "messageId",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "messageId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "email.get",
          "output": {
            "ref": "EmailMessage",
            "type": "object"
          },
          "required": [
            "messageId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "sender",
              "note": "Match the sender's address",
              "type": "text"
            },
            {
              "name": "subject",
              "note": "Match words in the subject",
              "type": "text"
            },
            {
              "name": "unread",
              "type": "boolean"
            },
            {
              "name": "after",
              "type": "datetime"
            },
            {
              "name": "before",
              "type": "datetime"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "email.list",
          "output": {
            "ref": "EmailPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "cursor",
              "note": "Carry over from the previous call's next_cursor",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "email.listNew",
          "output": {
            "ref": "SyncPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "gmail",
      "passthrough": false,
      "type": "email"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "to",
              "note": "One or more email addresses",
              "of": {
                "type": "text"
              },
              "required": true,
              "type": "list"
            },
            {
              "name": "subject",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            },
            {
              "name": "cc",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "bcc",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "html",
              "note": "Optional HTML body; plain text is still sent",
              "type": "longtext"
            }
          ],
          "name": "email.send",
          "output": {
            "ref": "SendResult",
            "type": "object"
          },
          "required": [
            "to",
            "subject",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "messageId",
              "note": "The message being replied to",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            },
            {
              "name": "replyAll",
              "note": "Reply to everyone on the message",
              "type": "boolean"
            },
            {
              "name": "html",
              "type": "longtext"
            }
          ],
          "name": "email.reply",
          "output": {
            "ref": "SendResult",
            "type": "object"
          },
          "required": [
            "messageId",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "messageId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "email.get",
          "output": {
            "ref": "EmailMessage",
            "type": "object"
          },
          "required": [
            "messageId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "sender",
              "note": "Match the sender's address",
              "type": "text"
            },
            {
              "name": "subject",
              "note": "Match words in the subject",
              "type": "text"
            },
            {
              "name": "unread",
              "type": "boolean"
            },
            {
              "name": "after",
              "type": "datetime"
            },
            {
              "name": "before",
              "type": "datetime"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "email.list",
          "output": {
            "ref": "EmailPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "cursor",
              "note": "Carry over from the previous call's next_cursor",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "email.listNew",
          "output": {
            "ref": "SyncPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "outlook",
      "passthrough": false,
      "type": "email"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "contact.list",
          "output": {
            "ref": "ContactPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "contactId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "contact.get",
          "output": {
            "ref": "Contact",
            "type": "object"
          },
          "required": [
            "contactId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "email",
              "note": "Give an email address or a name",
              "type": "text"
            },
            {
              "name": "name",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "contact.search",
          "output": {
            "ref": "ContactPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "company.list",
          "output": {
            "ref": "CompanyPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "stage",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "deal.list",
          "output": {
            "ref": "DealPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "hubspot",
      "passthrough": false,
      "type": "crm"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "contact.list",
          "output": {
            "ref": "ContactPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "contactId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "contact.get",
          "output": {
            "ref": "Contact",
            "type": "object"
          },
          "required": [
            "contactId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "email",
              "note": "Give an email address or a name",
              "type": "text"
            },
            {
              "name": "name",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "contact.search",
          "output": {
            "ref": "ContactPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "company.list",
          "output": {
            "ref": "CompanyPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "stage",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            }
          ],
          "name": "deal.list",
          "output": {
            "ref": "DealPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "salesforce",
      "passthrough": false,
      "type": "crm"
    },
    {
      "actions": [
        {
          "input": [],
          "name": "calendar.listCalendars",
          "output": {
            "of": {
              "ref": "CalendarRef",
              "type": "object"
            },
            "type": "list"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "calendarId",
              "note": "Leave empty for the default calendar",
              "type": "text"
            },
            {
              "name": "after",
              "type": "datetime"
            },
            {
              "name": "before",
              "type": "datetime"
            },
            {
              "name": "query",
              "note": "Match words in the title",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "calendar.listEvents",
          "output": {
            "ref": "EventPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "eventId",
              "required": true,
              "type": "text"
            },
            {
              "name": "calendarId",
              "type": "text"
            }
          ],
          "name": "calendar.getEvent",
          "output": {
            "ref": "CalendarEvent",
            "type": "object"
          },
          "required": [
            "eventId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "title",
              "required": true,
              "type": "text"
            },
            {
              "name": "startAt",
              "required": true,
              "type": "datetime"
            },
            {
              "name": "endAt",
              "required": true,
              "type": "datetime"
            },
            {
              "name": "description",
              "type": "longtext"
            },
            {
              "name": "location",
              "type": "text"
            },
            {
              "name": "allDay",
              "type": "boolean"
            },
            {
              "name": "attendees",
              "note": "Email addresses to invite",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "calendarId",
              "note": "Leave empty for the default calendar",
              "type": "text"
            }
          ],
          "name": "calendar.createEvent",
          "output": {
            "ref": "CalendarEvent",
            "type": "object"
          },
          "required": [
            "title",
            "startAt",
            "endAt"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "eventId",
              "required": true,
              "type": "text"
            },
            {
              "name": "title",
              "required": true,
              "type": "text"
            },
            {
              "name": "startAt",
              "required": true,
              "type": "datetime"
            },
            {
              "name": "endAt",
              "required": true,
              "type": "datetime"
            },
            {
              "name": "description",
              "type": "longtext"
            },
            {
              "name": "location",
              "type": "text"
            },
            {
              "name": "allDay",
              "type": "boolean"
            },
            {
              "name": "attendees",
              "note": "Email addresses to invite",
              "of": {
                "type": "text"
              },
              "type": "list"
            },
            {
              "name": "calendarId",
              "note": "Leave empty for the default calendar",
              "type": "text"
            }
          ],
          "name": "calendar.updateEvent",
          "output": {
            "ref": "CalendarEvent",
            "type": "object"
          },
          "required": [
            "eventId",
            "title",
            "startAt",
            "endAt"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "eventId",
              "required": true,
              "type": "text"
            },
            {
              "name": "calendarId",
              "type": "text"
            }
          ],
          "name": "calendar.cancelEvent",
          "output": {
            "type": "object"
          },
          "required": [
            "eventId"
          ],
          "writes": true
        }
      ],
      "auth": "fake",
      "id": "gcalendar",
      "passthrough": false,
      "type": "calendar"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "query",
              "note": "Match words in the file name",
              "type": "text"
            },
            {
              "name": "parentId",
              "note": "Only inside this folder",
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "drive.list",
          "output": {
            "ref": "DriveFilePage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "fileId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "drive.get",
          "output": {
            "ref": "DriveFile",
            "type": "object"
          },
          "required": [
            "fileId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "fileId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "drive.download",
          "output": {
            "type": "object"
          },
          "required": [
            "fileId"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "name",
              "required": true,
              "type": "text"
            },
            {
              "name": "mimeType",
              "note": "For example application/pdf",
              "required": true,
              "type": "text"
            },
            {
              "name": "contentBase64",
              "note": "The file's bytes, base64 encoded",
              "required": true,
              "type": "file"
            },
            {
              "name": "parentId",
              "note": "The folder to put it in",
              "type": "text"
            }
          ],
          "name": "drive.upload",
          "output": {
            "ref": "DriveFile",
            "type": "object"
          },
          "required": [
            "name",
            "mimeType",
            "contentBase64"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "fileId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "drive.delete",
          "output": {
            "type": "object"
          },
          "required": [
            "fileId"
          ],
          "writes": true
        }
      ],
      "auth": "fake",
      "id": "gdrive",
      "passthrough": false,
      "type": "files"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "project.list",
          "output": {
            "ref": "ProjectPage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "projectKey",
              "required": true,
              "type": "text"
            }
          ],
          "name": "issueType.list",
          "output": {
            "type": "object"
          },
          "required": [
            "projectKey"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "jql",
              "note": "A JQL query. Give this, or the filters below, not both",
              "type": "text"
            },
            {
              "name": "projectKey",
              "note": "For example ENG",
              "type": "text"
            },
            {
              "name": "status",
              "type": "text"
            },
            {
              "name": "assigneeId",
              "type": "text"
            },
            {
              "name": "text",
              "note": "Match words in the summary or description",
              "type": "text"
            },
            {
              "name": "updatedAfter",
              "type": "datetime"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "issue.search",
          "output": {
            "ref": "IssuePage",
            "type": "object"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "issueKey",
              "note": "For example ENG-14",
              "required": true,
              "type": "text"
            }
          ],
          "name": "issue.get",
          "output": {
            "ref": "Issue",
            "type": "object"
          },
          "required": [
            "issueKey"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "projectKey",
              "required": true,
              "type": "text"
            },
            {
              "name": "issueType",
              "note": "From issueType.list",
              "required": true,
              "type": "text"
            },
            {
              "name": "summary",
              "required": true,
              "type": "text"
            },
            {
              "name": "description",
              "type": "longtext"
            },
            {
              "name": "assigneeId",
              "note": "The account id, from user.search",
              "type": "text"
            },
            {
              "name": "priority",
              "type": "text"
            },
            {
              "name": "labels",
              "note": "Single words, no spaces",
              "of": {
                "type": "text"
              },
              "type": "list"
            }
          ],
          "name": "issue.create",
          "output": {
            "ref": "CreatedIssue",
            "type": "object"
          },
          "required": [
            "projectKey",
            "issueType",
            "summary"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "issueKey",
              "required": true,
              "type": "text"
            },
            {
              "name": "summary",
              "type": "text"
            },
            {
              "name": "description",
              "type": "longtext"
            },
            {
              "name": "assigneeId",
              "note": "The account id, from user.search",
              "type": "text"
            },
            {
              "name": "priority",
              "type": "text"
            },
            {
              "name": "labels",
              "note": "Single words, no spaces",
              "of": {
                "type": "text"
              },
              "type": "list"
            }
          ],
          "name": "issue.update",
          "output": {
            "type": "object"
          },
          "required": [
            "issueKey"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "issueKey",
              "required": true,
              "type": "text"
            }
          ],
          "name": "issue.transitions",
          "output": {
            "type": "object"
          },
          "required": [
            "issueKey"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "issueKey",
              "required": true,
              "type": "text"
            },
            {
              "name": "transitionId",
              "note": "From issue.transitions",
              "required": true,
              "type": "text"
            }
          ],
          "name": "issue.transition",
          "output": {
            "type": "object"
          },
          "required": [
            "issueKey",
            "transitionId"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "issueKey",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            }
          ],
          "name": "comment.add",
          "output": {
            "ref": "Comment",
            "type": "object"
          },
          "required": [
            "issueKey",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "issueKey",
              "required": true,
              "type": "text"
            },
            {
              "name": "pageToken",
              "note": "Carry over from the previous page's next_page_token",
              "type": "text"
            },
            {
              "name": "limit",
              "note": "How many to return at most",
              "type": "number"
            }
          ],
          "name": "comment.list",
          "output": {
            "ref": "CommentPage",
            "type": "object"
          },
          "required": [
            "issueKey"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "query",
              "required": true,
              "type": "text"
            },
            {
              "name": "projectKey",
              "type": "text"
            }
          ],
          "name": "user.search",
          "output": {
            "type": "object"
          },
          "required": [
            "query"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "email",
              "required": true,
              "type": "text"
            }
          ],
          "name": "user.findByEmail",
          "output": {
            "ref": "IssueUser",
            "type": "object"
          },
          "required": [
            "email"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "projectKey",
              "required": true,
              "type": "text"
            }
          ],
          "name": "project.watch",
          "output": {
            "type": "object"
          },
          "required": [
            "projectKey"
          ],
          "writes": false
        },
        {
          "input": [
            {
              "name": "projectKey",
              "required": true,
              "type": "text"
            }
          ],
          "name": "project.unwatch",
          "output": {
            "type": "object"
          },
          "required": [
            "projectKey"
          ],
          "writes": false
        },
        {
          "input": [],
          "name": "project.watched",
          "output": {
            "type": "object"
          },
          "required": [],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "jira",
      "passthrough": false,
      "type": "issues"
    },
    {
      "actions": [
        {
          "input": [
            {
              "name": "to",
              "note": "Phone number in international format",
              "required": true,
              "type": "text"
            },
            {
              "name": "text",
              "required": true,
              "type": "longtext"
            }
          ],
          "name": "message.send",
          "output": {
            "type": "object"
          },
          "required": [
            "to",
            "text"
          ],
          "writes": true
        },
        {
          "input": [
            {
              "name": "mediaId",
              "required": true,
              "type": "text"
            }
          ],
          "name": "media.get",
          "output": {
            "type": "object"
          },
          "required": [
            "mediaId"
          ],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "whatsapp",
      "passthrough": false,
      "type": "messaging"
    },
    {
      "actions": [
        {
          "input": [],
          "name": "model.list",
          "output": {
            "of": {
              "ref": "LlmModel",
              "type": "object"
            },
            "type": "list"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "model",
              "note": "A model id from model.list",
              "required": true,
              "type": "text"
            },
            {
              "name": "messages",
              "note": "The conversation so far",
              "of": {
                "type": "object"
              },
              "required": true,
              "type": "list"
            },
            {
              "name": "system",
              "note": "Instructions for the model",
              "type": "longtext"
            },
            {
              "name": "tools",
              "note": "Tools the model may ask to call",
              "of": {
                "type": "object"
              },
              "type": "list"
            },
            {
              "name": "maxTokens",
              "note": "Longest answer, in tokens",
              "type": "number"
            },
            {
              "name": "temperature",
              "note": "0 to 2; leave empty for the model's default",
              "type": "number"
            }
          ],
          "name": "chat.complete",
          "output": {
            "ref": "LlmReply",
            "type": "object"
          },
          "required": [
            "model",
            "messages"
          ],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "anthropic",
      "passthrough": false,
      "type": "llm"
    },
    {
      "actions": [
        {
          "input": [],
          "name": "model.list",
          "output": {
            "of": {
              "ref": "LlmModel",
              "type": "object"
            },
            "type": "list"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "model",
              "note": "A model id from model.list",
              "required": true,
              "type": "text"
            },
            {
              "name": "messages",
              "note": "The conversation so far",
              "of": {
                "type": "object"
              },
              "required": true,
              "type": "list"
            },
            {
              "name": "system",
              "note": "Instructions for the model",
              "type": "longtext"
            },
            {
              "name": "tools",
              "note": "Tools the model may ask to call",
              "of": {
                "type": "object"
              },
              "type": "list"
            },
            {
              "name": "maxTokens",
              "note": "Longest answer, in tokens",
              "type": "number"
            },
            {
              "name": "temperature",
              "note": "0 to 2; leave empty for the model's default",
              "type": "number"
            }
          ],
          "name": "chat.complete",
          "output": {
            "ref": "LlmReply",
            "type": "object"
          },
          "required": [
            "model",
            "messages"
          ],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "openai",
      "passthrough": false,
      "type": "llm"
    },
    {
      "actions": [
        {
          "input": [],
          "name": "model.list",
          "output": {
            "of": {
              "ref": "LlmModel",
              "type": "object"
            },
            "type": "list"
          },
          "required": [],
          "writes": false
        },
        {
          "input": [
            {
              "name": "model",
              "note": "A model id from model.list",
              "required": true,
              "type": "text"
            },
            {
              "name": "messages",
              "note": "The conversation so far",
              "of": {
                "type": "object"
              },
              "required": true,
              "type": "list"
            },
            {
              "name": "system",
              "note": "Instructions for the model",
              "type": "longtext"
            },
            {
              "name": "tools",
              "note": "Tools the model may ask to call",
              "of": {
                "type": "object"
              },
              "type": "list"
            },
            {
              "name": "maxTokens",
              "note": "Longest answer, in tokens",
              "type": "number"
            },
            {
              "name": "temperature",
              "note": "0 to 2; leave empty for the model's default",
              "type": "number"
            }
          ],
          "name": "chat.complete",
          "output": {
            "ref": "LlmReply",
            "type": "object"
          },
          "required": [
            "model",
            "messages"
          ],
          "writes": false
        }
      ],
      "auth": "fake",
      "id": "gemini",
      "passthrough": false,
      "type": "llm"
    }
  ],
  "types": {
    "Attachment": {
      "domain": "email",
      "fields": {
        "content_type": {
          "type": "text"
        },
        "name": {
          "type": "text"
        },
        "size": {
          "type": "number"
        }
      }
    },
    "CalendarEvent": {
      "domain": "calendar",
      "fields": {
        "all_day": {
          "type": "boolean"
        },
        "attendees": {
          "of": {
            "type": "text"
          },
          "type": "list"
        },
        "calendar_id": {
          "type": "text"
        },
        "description": {
          "type": "text"
        },
        "end_at": {
          "type": "datetime"
        },
        "id": {
          "type": "text"
        },
        "location": {
          "type": "text"
        },
        "start_at": {
          "type": "datetime"
        },
        "status": {
          "type": "text"
        },
        "title": {
          "type": "text"
        },
        "updated_at": {
          "type": "datetime"
        }
      }
    },
    "CalendarRef": {
      "domain": "calendar",
      "fields": {
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        },
        "primary": {
          "type": "boolean"
        }
      }
    },
    "Channel": {
      "domain": "chat",
      "fields": {
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        }
      }
    },
    "ChannelPage": {
      "domain": "chat",
      "fields": {
        "channels": {
          "of": {
            "ref": "Channel",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "ChatUser": {
      "domain": "chat",
      "fields": {
        "email": {
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        }
      }
    },
    "Comment": {
      "domain": "issues",
      "fields": {
        "author_id": {
          "type": "text"
        },
        "author_name": {
          "type": "text"
        },
        "created_at": {
          "type": "datetime"
        },
        "id": {
          "type": "text"
        },
        "issue_key": {
          "type": "text"
        },
        "text": {
          "type": "text"
        }
      }
    },
    "CommentPage": {
      "domain": "issues",
      "fields": {
        "comments": {
          "of": {
            "ref": "Comment",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "Company": {
      "domain": "crm",
      "fields": {
        "domain": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "industry": {
          "nullable": true,
          "type": "text"
        },
        "name": {
          "type": "text"
        }
      }
    },
    "CompanyPage": {
      "domain": "crm",
      "fields": {
        "items": {
          "of": {
            "ref": "Company",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "Contact": {
      "domain": "crm",
      "fields": {
        "company_id": {
          "nullable": true,
          "type": "text"
        },
        "email": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        },
        "phone": {
          "nullable": true,
          "type": "text"
        },
        "updated_at": {
          "nullable": true,
          "type": "datetime"
        }
      }
    },
    "ContactPage": {
      "domain": "crm",
      "fields": {
        "items": {
          "of": {
            "ref": "Contact",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "CreatedIssue": {
      "domain": "issues",
      "fields": {
        "id": {
          "type": "text"
        },
        "key": {
          "type": "text"
        },
        "url": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "Deal": {
      "domain": "crm",
      "fields": {
        "amount": {
          "nullable": true,
          "type": "any"
        },
        "close_date": {
          "nullable": true,
          "type": "date"
        },
        "company_id": {
          "nullable": true,
          "type": "text"
        },
        "contact_id": {
          "nullable": true,
          "type": "text"
        },
        "currency": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        },
        "stage": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "DealPage": {
      "domain": "crm",
      "fields": {
        "items": {
          "of": {
            "ref": "Deal",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "DriveFile": {
      "domain": "files",
      "fields": {
        "id": {
          "type": "text"
        },
        "mime_type": {
          "type": "text"
        },
        "modified_at": {
          "nullable": true,
          "type": "datetime"
        },
        "name": {
          "type": "text"
        },
        "parent_id": {
          "nullable": true,
          "type": "text"
        },
        "size": {
          "nullable": true,
          "type": "number"
        },
        "web_url": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "DriveFilePage": {
      "domain": "files",
      "fields": {
        "items": {
          "of": {
            "ref": "DriveFile",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "EmailMessage": {
      "domain": "email",
      "fields": {
        "attachments": {
          "of": {
            "ref": "Attachment",
            "type": "object"
          },
          "type": "list"
        },
        "cc": {
          "of": {
            "type": "text"
          },
          "type": "list"
        },
        "html": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "received_at": {
          "type": "datetime"
        },
        "sender": {
          "type": "text"
        },
        "subject": {
          "type": "text"
        },
        "text": {
          "type": "text"
        },
        "thread_id": {
          "type": "text"
        },
        "to": {
          "of": {
            "type": "text"
          },
          "type": "list"
        },
        "unread": {
          "type": "boolean"
        }
      }
    },
    "EmailPage": {
      "domain": "email",
      "fields": {
        "items": {
          "of": {
            "ref": "EmailMessage",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "EventPage": {
      "domain": "calendar",
      "fields": {
        "items": {
          "of": {
            "ref": "CalendarEvent",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "Issue": {
      "domain": "issues",
      "fields": {
        "assignee_id": {
          "nullable": true,
          "type": "text"
        },
        "created_at": {
          "type": "datetime"
        },
        "description": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "issue_type": {
          "type": "text"
        },
        "key": {
          "type": "text"
        },
        "labels": {
          "of": {
            "type": "text"
          },
          "type": "list"
        },
        "priority": {
          "nullable": true,
          "type": "text"
        },
        "project_key": {
          "type": "text"
        },
        "status": {
          "type": "text"
        },
        "summary": {
          "type": "text"
        },
        "updated_at": {
          "type": "datetime"
        },
        "url": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "IssuePage": {
      "domain": "issues",
      "fields": {
        "issues": {
          "of": {
            "ref": "Issue",
            "type": "object"
          },
          "type": "list"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "IssueUser": {
      "domain": "issues",
      "fields": {
        "email": {
          "nullable": true,
          "type": "text"
        },
        "id": {
          "type": "text"
        },
        "name": {
          "type": "text"
        }
      }
    },
    "LlmModel": {
      "domain": "llm",
      "fields": {
        "id": {
          "type": "text"
        },
        "label": {
          "type": "text"
        }
      }
    },
    "LlmReply": {
      "domain": "llm",
      "fields": {
        "model": {
          "type": "text"
        },
        "stop_reason": {
          "type": "text"
        },
        "text": {
          "type": "text"
        },
        "tool_calls": {
          "of": {
            "ref": "ToolCall",
            "type": "object"
          },
          "type": "list"
        },
        "usage": {
          "ref": "LlmUsage",
          "type": "object"
        }
      }
    },
    "LlmUsage": {
      "domain": "llm",
      "fields": {
        "input_tokens": {
          "type": "number"
        },
        "output_tokens": {
          "type": "number"
        }
      }
    },
    "Project": {
      "domain": "issues",
      "fields": {
        "id": {
          "type": "text"
        },
        "key": {
          "type": "text"
        },
        "name": {
          "type": "text"
        }
      }
    },
    "ProjectPage": {
      "domain": "issues",
      "fields": {
        "next_page_token": {
          "nullable": true,
          "type": "text"
        },
        "projects": {
          "of": {
            "ref": "Project",
            "type": "object"
          },
          "type": "list"
        }
      }
    },
    "SendResult": {
      "domain": "email",
      "fields": {
        "message_id": {
          "type": "text"
        },
        "sent_at": {
          "type": "datetime"
        },
        "thread_id": {
          "type": "text"
        }
      }
    },
    "SentMessage": {
      "domain": "messaging",
      "fields": {
        "message_id": {
          "type": "text"
        },
        "sent_at": {
          "type": "datetime"
        },
        "to": {
          "type": "text"
        }
      }
    },
    "SyncPage": {
      "domain": "email",
      "fields": {
        "deleted_ids": {
          "of": {
            "type": "text"
          },
          "type": "list"
        },
        "messages": {
          "of": {
            "ref": "EmailMessage",
            "type": "object"
          },
          "type": "list"
        },
        "next_cursor": {
          "nullable": true,
          "type": "text"
        },
        "next_page_token": {
          "nullable": true,
          "type": "text"
        }
      }
    },
    "ToolCall": {
      "domain": "llm",
      "fields": {
        "id": {
          "type": "text"
        },
        "input": {
          "type": "any"
        },
        "name": {
          "type": "text"
        },
        "signature": {
          "nullable": true,
          "type": "text"
        }
      }
    }
  }
}
;
