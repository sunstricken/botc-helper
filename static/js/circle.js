// Responsive circular Town Square layout inspired by bra1n/townsquare.

export function getTokenSizeClass(count, compact = false) {
  if (compact) {
    if (count <= 7) return "tok-md";
    if (count <= 10) return "tok-sm";
    if (count <= 13) return "tok-xs";
    return "tok-xxs";
  }
  if (count <= 6) return "tok-lg";
  if (count <= 10) return "tok-md";
  if (count <= 12) return "tok-sm";
  if (count <= 15) return "tok-xs";
  return "tok-xxs";
}

export function computeCirclePositions(count, rx = 41, ry = 40, rotationDeg = 0) {
  if (count <= 0) return [];
  const positions = [];
  const rotRad = (rotationDeg * Math.PI) / 180;
  for (let i = 0; i < count; i++) {
    // Start at 12 o'clock (-90 deg) + optional rotation offset, go clockwise
    const angleRad = -Math.PI / 2 + rotRad + (2 * Math.PI * i) / count;
    const leftPct = 50 + rx * Math.cos(angleRad);
    const topPct = 50 + ry * Math.sin(angleRad);
    const angleDeg = (angleRad * 180) / Math.PI;
    positions.push({ leftPct, topPct, angleDeg });
  }
  return positions;
}

export function renderTownSquareRing({
  container,
  seats,
  renderToken,
  centerHtml = "",
  compact = false,
  className = "",
  rotationDeg = 0,
}) {
  if (!container) return;
  const list = Array.isArray(seats) ? seats : [];
  const count = list.length;
  const sizeCls = getTokenSizeClass(count, compact);

  // Slightly widen radius when crowded so tokens never overlap
  const rx = count >= 16 ? 44.5 : count >= 13 ? 43 : count >= 9 ? 41.5 : 39.5;
  const ry = count >= 16 ? 44.5 : count >= 13 ? 43 : count >= 9 ? 41.5 : 39.5;
  const positions = computeCirclePositions(count, rx, ry, rotationDeg);

  const seatsHtml = list
    .map((seat, idx) => {
      const pos = positions[idx];
      return `
        <div class="circle-seat ${sizeCls}" style="left:${pos.leftPct.toFixed(2)}%; top:${pos.topPct.toFixed(2)}%;">
          ${renderToken(seat, idx, sizeCls)}
        </div>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="town-circle ${compact ? "is-compact" : ""} ${sizeCls} ${className}">
      <div class="circle-ring-decor" aria-hidden="true"></div>
      <div class="circle-center">${centerHtml}</div>
      ${seatsHtml}
    </div>
  `;
}
