/**
 * Flow-bundle helpers for Vissim .weg/.bew derived JSON + Zones_Lots mapping.
 */

/** Build linkNo -> geometry lookup from Links geojson */
export function indexLinkGeometries(linksGeoJSON) {
  const map = new Map();
  if (!linksGeoJSON?.features) return map;
  for (const f of linksGeoJSON.features) {
    const no = f.properties?.['$LINK:NO'];
    if (no == null || !f.geometry?.coordinates) continue;
    map.set(Number(no), f.geometry.coordinates);
  }
  return map;
}

/**
 * RELFLOW role: 1 = origin, 2 (or 0 in Zones_Lots) = destination.
 * File uses 1.0 / 0.0 pairs; treat ~1 as origin, everything else as destination.
 */
export function relflowRole(relflow) {
  const v = Number(relflow);
  if (!Number.isFinite(v)) return 'destination';
  if (Math.abs(v - 1) < 0.05) return 'origin';
  if (Math.abs(v - 2) < 0.05) return 'destination';
  return v > 0.5 ? 'origin' : 'destination';
}

/**
 * Parse Zones_Lots.txt (tab-separated VISION attribute file).
 * Returns zones with origin/destination connector links via RELFLOW
 * and DEMLATENT per lot/zone.
 */
export function parseZonesLots(text) {
  const lotToZone = new Map();
  const lotInfo = new Map(); // lot -> { zone, demLatent, relflow, role, link }
  const zoneMeta = new Map(); // zone -> { name, lots, links, connectors, demLatent }

  const lines = text.split(/\r?\n/);
  for (const line of lines) {
    if (!line.trim() || line.startsWith('$') || line.startsWith('*')) continue;
    const cols = line.split('\t');
    if (cols.length < 7) continue;
    const lot = Number(cols[0]);
    const name = (cols[1] || '').trim();
    const link = Number(cols[3]);
    const relflow = Number(cols[4]);
    const demLatent = Number(cols[5]);
    const zone = Number(cols[6]);
    if (!Number.isFinite(lot) || !Number.isFinite(zone)) continue;

    const role = relflowRole(relflow);
    const latent = Number.isFinite(demLatent) ? demLatent : 0;
    lotToZone.set(lot, zone);
    lotInfo.set(lot, { zone, demLatent: latent, relflow, role, link });
    if (!zoneMeta.has(zone)) {
      zoneMeta.set(zone, {
        name: name || String(zone),
        lots: new Set(),
        links: new Set(),
        connectors: [],
        demLatent: 0,
      });
    }
    const meta = zoneMeta.get(zone);
    meta.lots.add(lot);
    meta.demLatent += latent;
    if (Number.isFinite(link) && link > 0) {
      meta.links.add(link);
      meta.connectors.push({ lot, link, relflow, role, demLatent: latent });
    }
    if (name && (!meta.name || meta.name === String(zone))) meta.name = name;
  }

  const zones = [...zoneMeta.entries()]
    .map(([no, meta]) => ({
      no,
      name: meta.name,
      lots: [...meta.lots].sort((a, b) => a - b),
      links: [...meta.links].sort((a, b) => a - b),
      connectors: meta.connectors,
      demLatent: Math.round(meta.demLatent * 10) / 10,
    }))
    .sort((a, b) => a.no - b.no);

  return {
    zones,
    zoneList: zones.map((z) => z.no),
    lotToZone,
    lotInfo,
    zoneToLots: new Map(zones.map((z) => [z.no, new Set(z.lots)])),
  };
}

/** Flatten LineString / MultiLineString coords to a flat [lng,lat][] ring */
function flatLineCoords(coords) {
  if (!coords?.length) return null;
  // MultiLineString: [[[lng,lat],...], ...]
  if (Array.isArray(coords[0]?.[0])) {
    return coords.reduce((acc, part) => {
      if (Array.isArray(part?.[0])) acc.push(...part);
      return acc;
    }, []);
  }
  return coords;
}

/** First / last vertex of a LineString */
function lineStart(coords) {
  const ring = flatLineCoords(coords);
  if (!ring?.length) return null;
  const p = ring[0];
  return Array.isArray(p) && p.length >= 2 ? p : null;
}

function lineEnd(coords) {
  const ring = flatLineCoords(coords);
  if (!ring?.length) return null;
  const p = ring[ring.length - 1];
  return Array.isArray(p) && p.length >= 2 ? p : null;
}

/**
 * Build point GeoJSON for zone number badges — one on the origin connector
 * (RELFLOW≈1) and one on the destination connector (RELFLOW≈0 or 2).
 * Origin → start of link; destination → end of link.
 */
export function buildZoneLabelGeoJSON(zoneInfo, linkGeomIndex) {
  const features = [];
  if (!zoneInfo?.zones) return { type: 'FeatureCollection', features };

  for (const zone of zoneInfo.zones) {
    const connectors = zone.connectors?.length
      ? zone.connectors
      : (zone.links || []).map((link, i) => ({
          lot: zone.lots?.[i] ?? i,
          link,
          relflow: i === 0 ? 1 : 0,
          role: i === 0 ? 'origin' : 'destination',
        }));

    for (const c of connectors) {
      const linkNo = Number(c.link);
      const coords = linkGeomIndex.get(linkNo);
      const role = c.role || relflowRole(c.relflow);
      const point =
        role === 'origin'
          ? lineStart(coords) || lineEnd(coords)
          : lineEnd(coords) || lineStart(coords);
      if (!point) continue;
      // Numeric id required by Mapbox GeoJSON sources (string ids can drop features)
      const fid = zone.no * 100000 + (role === 'origin' ? 10000 : 20000) + linkNo;
      features.push({
        type: 'Feature',
        id: fid,
        geometry: { type: 'Point', coordinates: point },
        properties: {
          ID: fid,
          ZONE: zone.no,
          NAME: zone.name,
          LABEL: String(zone.no),
          ROLE: role,
          LINK: linkNo,
          RELFLOW: c.relflow,
        },
      });
    }
  }
  return { type: 'FeatureCollection', features };
}

/**
 * Latent demand labels at the same positions as zone number badges
 * (origin = link start, destination = link end).
 */
export function buildLatentLabelGeoJSON(zoneInfo, linkGeomIndex, { onlyPositive = true } = {}) {
  const zoneGeo = buildZoneLabelGeoJSON(zoneInfo, linkGeomIndex);
  const latentByZone = new Map(
    (zoneInfo?.zones || []).map((z) => [z.no, Number(z.demLatent) || 0])
  );
  const features = [];
  for (const f of zoneGeo.features) {
    const zoneNo = f.properties.ZONE;
    const latent = latentByZone.get(zoneNo) ?? 0;
    if (onlyPositive && latent <= 0) continue;
    const rounded = Math.round(latent * 10) / 10;
    features.push({
      type: 'Feature',
      id: f.id,
      geometry: f.geometry,
      properties: {
        ZONE: zoneNo,
        ROLE: f.properties.ROLE,
        LATENT: rounded,
        LABEL: String(rounded),
      },
    });
  }
  return { type: 'FeatureCollection', features };
}

/** First hour is warm-up (AM 4–5am, PM 1–2pm) — 4 × 15-min slots. */
const WARMUP_SLOTS = 4;

/** Sum volumes for selected 0-based sub-interval indexes. */
function sumVols(vols, intervalIndexes) {
  if (!vols?.length) return 0;
  const idxs = Array.isArray(intervalIndexes) ? intervalIndexes : [intervalIndexes];
  return idxs.reduce((s, i) => s + (vols[i] || 0), 0);
}

/**
 * Group 15-min intervals into hourly buckets for the UI.
 * Skips the first hour (warm-up: 4–5am / 1–2pm).
 * Returns [{ id, label, indexes }] where indexes are 0-based vol slots.
 */
export function buildHourlyIntervals(intervals) {
  if (!intervals?.length) return [];
  const hours = [];
  const sorted = [...intervals].sort((a, b) => a.index - b.index);
  // Skip first 4 × 15-min slots (warm-up hour)
  for (let i = WARMUP_SLOTS; i < sorted.length; i += 4) {
    const chunk = sorted.slice(i, i + 4);
    if (!chunk.length) continue;
    const startLabel = chunk[0].label.split('-')[0];
    const endLabel = chunk[chunk.length - 1].label.split('-')[1] || chunk[chunk.length - 1].label;
    hours.push({
      id: `h${chunk[0].index}`,
      label: `${startLabel}-${endLabel}`,
      indexes: chunk.map((iv) => iv.index - 1),
    });
  }
  return hours;
}

/**
 * Resolve flowInterval select value → 0-based index array.
 * "all" = every non-warm-up slot from the hourly list.
 */
export function resolveIntervalIndexes(flowInterval, hourlyIntervals) {
  const hours = hourlyIntervals || [];
  if (flowInterval === 'all' || !flowInterval) {
    return hours.flatMap((h) => h.indexes);
  }
  const hour = hours.find((h) => h.id === flowInterval);
  if (hour) return hour.indexes;
  // Legacy: raw 1-based 15-min index (ignore if inside warm-up)
  const n = Number(flowInterval);
  if (Number.isFinite(n) && n > WARMUP_SLOTS) return [n - 1];
  return hours.flatMap((h) => h.indexes);
}

/** True if path traverses linkNo (via any edge LINKSEQ). */
export function pathUsesLink(path, edges, linkNo) {
  const target = Number(linkNo);
  if (!Number.isFinite(target)) return false;
  for (const edgeNo of path.edges || []) {
    const edge = edges?.[String(edgeNo)];
    if (!edge?.links?.length) continue;
    for (const l of edge.links) {
      if (Number(l) === target) return true;
    }
  }
  return false;
}

/** Normalize viaLink / viaLinks into a number[] (empty = no filter). */
function normalizeViaLinks(viaLink, viaLinks) {
  const list = [];
  if (Array.isArray(viaLinks)) {
    for (const v of viaLinks) {
      const n = Number(v);
      if (Number.isFinite(n)) list.push(n);
    }
  } else if (viaLink != null && viaLink !== '') {
    const n = Number(viaLink);
    if (Number.isFinite(n)) list.push(n);
  }
  return [...new Set(list)];
}

/** viaMode 'and' = path must use every link; 'or' = path must use any link. */
function pathMatchesViaLinks(path, edges, vias, viaMode = 'and') {
  if (!vias.length) return true;
  if (viaMode === 'or') {
    return vias.some((link) => pathUsesLink(path, edges, link));
  }
  return vias.every((link) => pathUsesLink(path, edges, link));
}

/**
 * Aggregate path volumes onto links for a flow bundle.
 * Filter by parking-lot sets (from zone selection) or 'all'.
 * Optional viaLink / viaLinks + viaMode ('and'|'or') for select-link analysis.
 * intervalIndexes: 'all' | number[] (0-based)
 *
 * Each path's volume is applied at most once per link. Consecutive Vissim
 * edges share boundary links in LINKSEQ; counting those twice caused
 * double-counted volumes at merges.
 */
export function aggregateFlowBundle(bundle, filter) {
  const linkVol = new Map();
  if (!bundle?.paths?.length) return linkVol;

  const {
    fromLots,
    toLots,
    intervalIndexes = 'all',
    viaLink = null,
    viaLinks = null,
    viaMode = 'and',
  } = filter;
  const edges = bundle.edges || {};
  const vias = normalizeViaLinks(viaLink, viaLinks);

  for (const path of bundle.paths) {
    if (fromLots !== 'all' && !fromLots.has(path.from)) continue;
    if (toLots !== 'all' && !toLots.has(path.to)) continue;
    if (!pathMatchesViaLinks(path, edges, vias, viaMode)) continue;

    const vol = sumVols(path.vols, intervalIndexes);
    if (vol <= 0) continue;

    const seenLinks = new Set();
    for (const edgeNo of path.edges) {
      const edge = edges[String(edgeNo)];
      if (!edge?.links?.length) continue;
      for (const linkNo of edge.links) {
        if (seenLinks.has(linkNo)) continue;
        seenLinks.add(linkNo);
        linkVol.set(linkNo, (linkVol.get(linkNo) || 0) + vol);
      }
    }
  }

  return linkVol;
}

/**
 * Build a single polyline for an edge by chaining its link geometries.
 */
function edgePolyline(links, linkGeomIndex) {
  const coords = [];
  const seenLinks = new Set();
  for (const linkNo of links || []) {
    if (seenLinks.has(linkNo)) continue;
    seenLinks.add(linkNo);
    const ring = flatLineCoords(linkGeomIndex.get(Number(linkNo)));
    if (!ring?.length) continue;
    for (const pt of ring) {
      if (!Array.isArray(pt) || pt.length < 2) continue;
      const prev = coords[coords.length - 1];
      if (prev && prev[0] === pt[0] && prev[1] === pt[1]) continue;
      coords.push(pt);
    }
  }
  return coords.length >= 2 ? coords : null;
}

/**
 * Network (.bew) mode: one feature per edge with that edge's VOLNEW.
 * Avoids painting the same edge volume onto every link in LINKSEQ and
 * then summing shared links (which caused double-counting at junctions).
 */
export function edgeVolumesToGeoJSON(bundle, intervalIndexes, linkGeomIndex, opts = {}) {
  const { percentBase = null, percentOnly = false } = opts;
  const features = [];
  if (!bundle?.edgeCosts || !bundle?.edges) {
    return { type: 'FeatureCollection', features };
  }

  for (const [edgeNo, cost] of Object.entries(bundle.edgeCosts)) {
    const vol = sumVols(cost.vol, intervalIndexes);
    if (vol <= 0) continue;
    const edge = bundle.edges[edgeNo];
    const coords = edgePolyline(edge?.links, linkGeomIndex);
    if (!coords) continue;
    const rounded = Math.round(vol);
    let label = String(rounded);
    let pct = null;
    if (percentBase != null && percentBase > 0) {
      pct = Math.round((vol / percentBase) * 1000) / 10;
      label = percentOnly ? `${pct}%` : `${rounded} (${pct}%)`;
    }
    features.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: coords },
      properties: {
        EDGENO: Number(edgeNo),
        VOL: Math.round(vol * 10) / 10,
        VOL_PCT: pct,
        VOL_LABEL: label,
      },
    });
  }
  features.sort((a, b) => a.properties.VOL - b.properties.VOL);
  return { type: 'FeatureCollection', features };
}

/**
 * Convert link volume map + geometry index into GeoJSON FeatureCollection.
 * opts.percentBase > 0 → VOL_LABEL includes % of that base (select-link %).
 */
export function linkVolumesToGeoJSON(linkVol, linkGeomIndex, opts = {}) {
  const { percentBase = null, percentOnly = false } = opts;
  const features = [];
  for (const [linkNo, vol] of linkVol.entries()) {
    const coords = linkGeomIndex.get(Number(linkNo));
    if (!coords || vol <= 0) continue;
    const rounded = Math.round(vol);
    let label = String(rounded);
    let pct = null;
    if (percentBase != null && percentBase > 0) {
      pct = Math.round((vol / percentBase) * 1000) / 10; // one decimal
      label = percentOnly ? `${pct}%` : `${rounded} (${pct}%)`;
    }
    features.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: coords },
      properties: {
        LINKNO: Number(linkNo),
        VOL: Math.round(vol * 10) / 10,
        VOL_PCT: pct,
        VOL_LABEL: label,
      },
    });
  }
  features.sort((a, b) => a.properties.VOL - b.properties.VOL);
  return { type: 'FeatureCollection', features };
}

export function pathCountForLots(bundle, fromLots, toLots, viaLinks = null, viaMode = 'and') {
  if (!bundle?.paths) return 0;
  const vias = normalizeViaLinks(null, viaLinks);
  const edges = bundle.edges || {};
  return bundle.paths.filter((p) => {
    if (fromLots !== 'all' && !fromLots.has(p.from)) return false;
    if (toLots !== 'all' && !toLots.has(p.to)) return false;
    if (!pathMatchesViaLinks(p, edges, vias, viaMode)) return false;
    return p.vols.some((v) => v > 0);
  }).length;
}

/**
 * Assigned volume by origin/destination zone from .weg paths for the
 * selected intervals, plus DEMLATENT from Zones_Lots.
 * approxDemandFrom ≈ assignedFrom + demLatent (rough; latent file may be 0).
 */
export function buildZoneDemandSummary(bundle, zoneInfo, intervalIndexes) {
  const rows = [];
  if (!zoneInfo?.zones?.length) {
    return { rows, totals: emptyDemandTotals(), note: 'No zone mapping loaded' };
  }

  const byZone = new Map();
  for (const z of zoneInfo.zones) {
    byZone.set(z.no, {
      zone: z.no,
      name: z.name,
      assignedFrom: 0,
      assignedTo: 0,
      demLatent: z.demLatent || 0,
    });
  }

  const lotToZone = zoneInfo.lotToZone || new Map();
  if (bundle?.paths?.length) {
    for (const path of bundle.paths) {
      const vol = sumVols(path.vols, intervalIndexes);
      if (vol <= 0) continue;
      const fromZ = lotToZone.get(path.from);
      const toZ = lotToZone.get(path.to);
      if (fromZ != null && byZone.has(fromZ)) {
        byZone.get(fromZ).assignedFrom += vol;
      }
      if (toZ != null && byZone.has(toZ)) {
        byZone.get(toZ).assignedTo += vol;
      }
    }
  }

  let totals = emptyDemandTotals();
  for (const row of byZone.values()) {
    row.assignedFrom = Math.round(row.assignedFrom * 10) / 10;
    row.assignedTo = Math.round(row.assignedTo * 10) / 10;
    row.approxDemandFrom = Math.round((row.assignedFrom + row.demLatent) * 10) / 10;
    row.latentShare =
      row.approxDemandFrom > 0
        ? Math.round((row.demLatent / row.approxDemandFrom) * 1000) / 10
        : 0;
    totals.assignedFrom += row.assignedFrom;
    totals.assignedTo += row.assignedTo;
    totals.demLatent += row.demLatent;
    totals.approxDemandFrom += row.approxDemandFrom;
    if (row.assignedFrom > 0 || row.assignedTo > 0 || row.demLatent > 0) {
      rows.push(row);
    }
  }
  rows.sort((a, b) => b.assignedFrom - a.assignedFrom);
  totals = {
    assignedFrom: Math.round(totals.assignedFrom * 10) / 10,
    assignedTo: Math.round(totals.assignedTo * 10) / 10,
    demLatent: Math.round(totals.demLatent * 10) / 10,
    approxDemandFrom: Math.round(totals.approxDemandFrom * 10) / 10,
  };
  const note =
    totals.demLatent <= 0
      ? 'DEMLATENT is 0 in Zones_Lots.txt — re-export from Vissim if you need latent demand.'
      : null;
  return { rows, totals, note };
}

function emptyDemandTotals() {
  return { assignedFrom: 0, assignedTo: 0, demLatent: 0, approxDemandFrom: 0 };
}

/** Sum of matching path volumes (each path once) — select-link % denominator. */
export function sumMatchingPathVolume(bundle, filter) {
  if (!bundle?.paths?.length) return 0;
  const {
    fromLots = 'all',
    toLots = 'all',
    intervalIndexes = 'all',
    viaLink = null,
    viaLinks = null,
    viaMode = 'and',
  } = filter;
  const edges = bundle.edges || {};
  const vias = normalizeViaLinks(viaLink, viaLinks);
  let total = 0;
  for (const path of bundle.paths) {
    if (fromLots !== 'all' && !fromLots.has(path.from)) continue;
    if (toLots !== 'all' && !toLots.has(path.to)) continue;
    if (!pathMatchesViaLinks(path, edges, vias, viaMode)) continue;
    total += sumVols(path.vols, intervalIndexes);
  }
  return total;
}

/** Resolve zone selection to lot set */
export function lotsForZoneSelection(zoneInfo, zoneSel) {
  if (zoneSel === 'all') return 'all';
  if (typeof zoneSel === 'string' && zoneSel.startsWith('lot:')) {
    const lotNo = Number(zoneSel.slice(4));
    return Number.isFinite(lotNo) ? new Set([lotNo]) : new Set();
  }
  const zoneNo = Number(zoneSel);
  return zoneInfo?.zoneToLots?.get(zoneNo) || new Set();
}
