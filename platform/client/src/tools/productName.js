/** Names shown for product ids. Others show as their id. */
const NAMES = { platform: "Celeris Bridge" };

export function productName(id) {
  return NAMES[id] || id;
}
