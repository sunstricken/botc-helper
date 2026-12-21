// Pure offline inline SVG icon library for UI controls and Blood on the Clocktower roles.

const UI_PATHS = {
  clocktower:
    '<path d="M12 2L9.5 6H7v3h1.2L7 14v6H5v2h14v-2h-2v-6l-1.2-5H17V6h-2.5L12 2z"/><circle cx="12" cy="11.5" r="2.1" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M12 10.2v1.4l.9.7" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" stroke-linecap="round"/>',
  shroud:
    '<path d="M6 2h12v18l-6-4-6 4V2z" fill="currentColor" stroke="none"/><path d="M9 6h6M9 9.5h6" stroke="#18131d" stroke-width="1.5" stroke-linecap="round"/>',
  ghost:
    '<path d="M12 3l6.5 9L12 21 5.5 12 12 3z"/>',
  qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM18 14h3v3h-3zM14 18h3v3h-3zM18 18h3v3h-3z" fill="currentColor" stroke="none"/>',
  grimoire:
    '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M12 7v6M9.5 9.5h5"/>',
  circle:
    '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="4" r="1.6" fill="currentColor"/><circle cx="20" cy="12" r="1.6" fill="currentColor"/><circle cx="12" cy="20" r="1.6" fill="currentColor"/><circle cx="4" cy="12" r="1.6" fill="currentColor"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  users:
    '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  scroll:
    '<path d="M8 21h12a2 2 0 0 0 2-2v-2H10v2a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v3h4"/><path d="M19 17V5a2 2 0 0 0-2-2H4"/><path d="M10 8h6M10 12h6"/>',
  book: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
  note: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
  settings:
    '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  upload:
    '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  warn: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  close: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  sword:
    '<path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6"/><path d="M16 16l4 4"/><path d="M19 21l2-2"/>',
  target:
    '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/><line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/>',
  crown:
    '<path d="M2 18l2-11 5 4 3-6 3 6 5-4 2 11H2z"/><line x1="2" y1="21" x2="22" y2="21"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
  skull:
    '<circle cx="9" cy="12" r="1.2" fill="currentColor"/><circle cx="15" cy="12" r="1.2" fill="currentColor"/><path d="M8 20v-2a7 7 0 1 1 8 0v2h-2v-1.5h-4V20H8z"/>',
  hand: '<path d="M18 11V6a2 2 0 0 0-4 0v4"/><path d="M14 10V4a2 2 0 0 0-4 0v6"/><path d="M10 10.5V6a2 2 0 0 0-4 0v8"/><path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2a8 8 0 0 1-6.5-3.4L3 14.5a2 2 0 0 1 3-2.6L8 14"/>',
  chevron: '<polyline points="9 18 15 12 9 6"/>',
  shuffle:
    '<polyline points="16 3 21 3 21 8"/><line x1="4" y1="20" x2="21" y2="3"/><polyline points="21 16 21 21 16 21"/><line x1="15" y1="15" x2="21" y2="21"/><line x1="4" y1="4" x2="9" y2="9"/>',
  download:
    '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  trash:
    '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>',
  unbind:
    '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/><line x1="2" y1="2" x2="22" y2="22"/>',
  idcard:
    '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="11" r="2.2"/><path d="M6 16.5c.8-1.5 2-2.2 3-2.2s2.2.7 3 2.2"/><line x1="14.5" y1="10" x2="18.5" y2="10"/><line x1="14.5" y1="14" x2="18.5" y2="14"/>',
  sparkles:
    '<path d="M12 3l1.8 4.8L18.5 9.5l-4.7 1.7L12 16l-1.8-4.8L5.5 9.5l4.7-1.7L12 3z"/><path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16z"/>',
  tv: '<rect x="2" y="4" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="18" x2="12" y2="21"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="M21 2l-9.6 9.6"/><path d="M15.5 7.5l3 3L22 7l-3-3"/>',
  arrowUp: '<line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/>',
  arrowDown: '<line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/>',
  send: '<line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>',
  undo: '<polyline points="9 14 4 9 9 4"/><path d="M20 20v-7a4 4 0 0 0-4-4H4"/>',
  redo: '<polyline points="15 14 20 9 15 4"/><path d="M4 20v-7a4 4 0 0 1 4-4h12"/>',
  rotate: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  eyeOff: '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/>',
  clock: '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/>',
};

const ROLE_PATHS = {
  // Townsfolk (13)
  washerwoman:
    '<path d="M5 6h14l-1.5 13h-11L5 6z"/><path d="M6.5 11c2-1.5 3.5 1.5 5.5 0s3.5 1.5 5.5 0"/>',
  librarian:
    '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><line x1="9" y1="7" x2="16" y2="7"/><line x1="9" y1="11" x2="16" y2="11"/>',
  investigator:
    '<circle cx="10.5" cy="10.5" r="6"/><line x1="15" y1="15" x2="20.5" y2="20.5"/><circle cx="10.5" cy="10.5" r="2"/>',
  chef: '<path d="M6 13.5a4 4 0 0 1-1-7.8A5 5 0 0 1 14.5 4 4 4 0 0 1 19 13.5V18H6v-4.5z"/><line x1="6" y1="21" x2="19" y2="21"/>',
  empath:
    '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.6 1-1a5.5 5.5 0 0 0 0-7.8z"/>',
  fortune_teller:
    '<circle cx="12" cy="10" r="6.5"/><path d="M7.5 19h9l-1.5-2.5h-6L7.5 19z"/><path d="M9.5 8.5a3 3 0 0 1 3-2"/>',
  undertaker:
    '<path d="M8 3h8l3 5-3 13H8L5 8l3-5z"/><path d="M12 7v8M9.5 10h5"/>',
  monk: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 7v9M8.5 10.5h7"/>',
  ravenkeeper:
    '<path d="M3 16c3-7 8-11 16-11-2 4-4 6-8 8l-3 5-5-2z"/><circle cx="15.5" cy="7.5" r="1" fill="currentColor"/>',
  virgin:
    '<path d="M12 3c2.5 3.5 3.5 6.5 0 10-3.5-3.5-2.5-6.5 0-10z"/><path d="M12 13v8"/><path d="M8 15c2 .5 3 2 4 4 1-2 2-3.5 4-4"/>',
  slayer:
    '<path d="M4 20l9-9"/><path d="M14 4l6 6-4 4-6-6 4-4z"/><path d="M6 14l4 4"/>',
  soldier:
    '<path d="M12 3l8 3.5V12c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6.5L12 3z"/><circle cx="12" cy="11.5" r="2.5"/>',
  mayor:
    '<path d="M4 18h16l1-9-5 3-4-7-4 7-5-3 1 9z"/><line x1="5" y1="21" x2="19" y2="21"/>',
  // Outsiders (4)
  butler:
    '<path d="M4 16h16"/><path d="M6 16a6 6 0 0 1 12 0"/><circle cx="12" cy="8.5" r="1.4"/><path d="M8 19.5h8"/>',
  drunk:
    '<path d="M8 3h8l-1 13a3 3 0 0 1-6 0L8 3z"/><path d="M8.5 9c2 1 5-1 7 0"/><line x1="7" y1="20" x2="17" y2="20"/>',
  recluse:
    '<path d="M12 3a6 6 0 0 0-6 6v5l-2 4h16l-2-4V9a6 6 0 0 0-6-6z"/><path d="M9 12h6"/>',
  saint:
    '<ellipse cx="12" cy="6" rx="6" ry="2.2"/><path d="M12 10v11M7.5 14.5h9"/>',
  // Minions (4)
  poisoner:
    '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3"/><path d="M7.5 15h9"/>',
  spy: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="1" fill="currentColor"/>',
  scarlet_woman:
    '<path d="M12 3c2 4 6 5.5 6 10a6 6 0 0 1-12 0c0-3 2-5.5 3-7 0 2 1 3 2 3-1-2 0-4.5 1-6z"/>',
  baron:
    '<path d="M5 17h14l1-9-4 3-4-5-4 5-4-3 1 9z"/><circle cx="12" cy="4" r="1" fill="currentColor"/>',
  // Demon (1)
  imp: '<path d="M5 5c1 3 3 4.5 4.5 5 1-.7 4-.7 5 0C16 9.5 18 8 19 5c1.5 4 1 8.5-1.5 11.5-1.5 2-3.5 3.5-5.5 4.5-2-1-4-2.5-5.5-4.5C4 13.5 3.5 9 5 5z"/><circle cx="9.5" cy="13" r="1" fill="currentColor"/><circle cx="14.5" cy="13" r="1" fill="currentColor"/>',
};

const TEAM_FALLBACK_PATHS = {
  townsfolk: '<path d="M12 3l8 4v5c0 4.5-3.2 8.2-8 9.5C7.2 20.2 4 16.5 4 12V7l8-4z"/>',
  outsider: '<path d="M12 2l3 7h7l-5.5 4.5L18.5 21 12 16.5 5.5 21l2-7.5L2 9h7l3-7z"/>',
  minion: '<path d="M12 3l9 16H3L12 3z"/><path d="M12 9v5"/>',
  demon: '<path d="M5 5l4 4 3-5 3 5 4-4v8a7 7 0 0 1-14 0V5z"/>',
  traveller: '<circle cx="12" cy="12" r="9"/><polygon points="10 14 14 10 12 6 10 14"/>',
  fabled: '<path d="M12 2l2.6 6.2L21 9l-5 4.2L17.6 20 12 16.6 6.4 20 8 13.2 3 9l6.4-.8L12 2z"/>',
  loric: '<path d="M4 20h16M7 20V10l5-6 5 6v10"/><circle cx="12" cy="12" r="2"/>',
};

export function uiIcon(name, size = 18, className = "") {
  const body = UI_PATHS[name] || UI_PATHS.clocktower;
  const cls = className ? ` class="ui-icon ${className}"` : ' class="ui-icon"';
  return `<svg${cls} width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}

export function roleIcon(roleId, team = "townsfolk", size = 24) {
  const body = ROLE_PATHS[roleId] || TEAM_FALLBACK_PATHS[team] || UI_PATHS.clocktower;
  return `<svg class="role-svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}
