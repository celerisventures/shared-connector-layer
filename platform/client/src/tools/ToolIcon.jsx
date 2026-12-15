/** Brand marks for Connected Apps cards. Falls back to meta initials. */
import { toolMeta } from "./meta.js";

const LOGO_VER = "4";
const LOGO_SRC = {
  slack: `/logos/slack.svg?v=${LOGO_VER}`,
  gmail: `/logos/gmail.svg?v=${LOGO_VER}`,
  outlook: `/logos/outlook.svg?v=${LOGO_VER}`,
  hubspot: `/logos/hubspot.svg?v=${LOGO_VER}`,
  salesforce: `/logos/salesforce.svg?v=${LOGO_VER}`,
  gcalendar: `/logos/gcalendar.svg?v=${LOGO_VER}`,
  gdrive: `/logos/gdrive.svg?v=${LOGO_VER}`,
  teams: `/logos/teams.svg?v=${LOGO_VER}`,
  whatsapp: `/logos/whatsapp.svg?v=${LOGO_VER}`,
};

export default function ToolIcon({ id, className = "tool-icon" }) {
  const src = LOGO_SRC[id];
  const meta = toolMeta(id);

  if (src) {
    return (
      <span className={className} data-tool-icon={id}>
        <img src={src} alt="" width={28} height={28} draggable={false} />
      </span>
    );
  }

  return (
    <span className={`${className} tool-icon--fallback`} data-tool-icon={id}>
      {meta.icon}
    </span>
  );
}
